"""Temporal confirmation, run-scoped baselines and duplicate suppression."""
from collections import Counter
from dataclasses import dataclass
import time
from .detectors import crop, chat_lines, window_rectangles, template_present, same_rect, known_hud_rect, reset_button, village_button_in
from .models import GameEvent
from .channel2 import measurement_details
from .detectors import centered_reset_rect
from vision.regions import LocalROIAligner, search_rect as roi_search_rect, extract


@dataclass(frozen=True)
class Features:
    chat: dict
    windows: tuple
    reset: bool
    known_window: bool


class EventDetector:
    SETTLES = {"WHITE_CHAT": 300., "PRIVATE_MESSAGE": 300., "CHANNEL2_DROP": 300.,
                 "RESET": 60., "UNEXPECTED_WINDOW": 60., "NAME_GUARD": 60.}

    def __init__(self):
        from vision.runtime import configure_image_runtime
        configure_image_runtime()
        self.running = False
        self._token = None
        self._features = None
        self._baseline_windows = ()
        self._last_sent = {}
        self._critical_watch = {}
        self._critical_absent = {}
        self._initial_scan = False
        self.reset_button = None
        self.last_timings = {}
        self.last_channel2_diagnostics = {}
        self.roi_aligner = LocalROIAligner()
        self._reset()

    def _reset(self):
        self._stable = {}
        self._chat_seen = {k: Counter() for k in ("WHITE_CHAT", "PRIVATE_MESSAGE")}
        self._chat_pending = {}
        self._chat_initialized = False
        self._window_pending = []

    def set_running(self, running):
        self.running = bool(running)
        if not self.running:
            self._critical_watch.clear()
            self._critical_absent.clear()
        self._reset()
        self._initial_scan = self.running
        if self.running:
            # Existing events are actionable on the first confirmed image after
            # Start/Home. An open popup must never become the new safe baseline.
            self._baseline_windows = ()
            self._chat_initialized = True
        elif self._features is not None:
            self._baseline_windows = self._features.windows
            self._remember_chat(self._features.chat)

    def invalidate(self):
        self.reset_button = None
        self._token = None
        self._features = None
        self.roi_aligner = LocalROIAligner()
        self._reset()

    def _remember_chat(self, chat):
        for kind, counter in chat.items():
            self._chat_seen[kind] |= counter
            # Bounded session history. Moving old lines does not create messages.
            while len(self._chat_seen[kind]) > 512:
                del self._chat_seen[kind][next(iter(self._chat_seen[kind]))]
        self._chat_initialized = True

    def _confirmed(self, name, present, now, delay=.3):
        if not present:
            self._stable.pop(name, None)
            return False
        since = self._stable.setdefault(name, now)
        return now-since >= delay

    def _repeat_critical(self, features, now, emit):
        # Only events first observed during a run survive STOP. Idle configuration
        # never arms new alerts. A real frame is required after capture invalidation.
        for kind, (message, rect) in list(self._critical_watch.items()):
            # Multiple popup styles share one event. Closing/moving one must not
            # stop reminders while a second unwanted window remains visible.
            present = features.reset if kind == "RESET" else features.known_window or bool(features.windows)
            if present:
                self._critical_absent.pop(kind, None)
                if kind == "UNEXPECTED_WINDOW":
                    message = "Unexpected window remains visible. Manual review required."
                    rect = features.windows[0] if features.windows else None
                emit(kind, message, True, rect=rect)
            else:
                since = self._critical_absent.setdefault(kind, now)
                if now-since >= .5:
                    self._critical_watch.pop(kind, None)
                    self._critical_absent.pop(kind, None)

    def observe(self, frame, state, settings, templates, epoch, offset=(0, 0), now=None,
                frame_id=None, lane='all', reset_hint=None):
        now = time.monotonic() if now is None else now
        if lane not in ('all', 'channel2', 'chat', 'reset', 'windows'):
            raise ValueError('Unknown event analysis lane')
        do_channel2, do_chat = lane in ('all', 'channel2'), lane in ('all', 'chat')
        do_reset, do_windows = lane in ('all', 'reset'), lane in ('all', 'windows')
        last_channel2 = self._last_sent.get('CHANNEL2_DROP')
        self.last_channel2_diagnostics = {
            **measurement_details(state, settings), 'frame_id': frame_id,
            'capture_epoch': epoch, 'revision': settings.revision, 'running': self.running,
            'threshold': 99., 'confirmation_seconds': .25,
            'settle_seconds': self.SETTLES['CHANNEL2_DROP'],
            'settle_remaining': (max(0., self.SETTLES['CHANNEL2_DROP']-(now-last_channel2))
                                   if last_channel2 is not None else 0.),
            'reason': 'lane_excludes_channel2' if not do_channel2 else 'no_image_baseline',
        }
        token = (epoch, settings.revision)
        if token != self._token:
            self.reset_button = None
            self._features = None
            self.roi_aligner = LocalROIAligner()
            self._reset()
            self._token = token
            if self.running:
                self._chat_initialized = True
        if frame is not None:
            features_started = time.monotonic()
            search_rect = centered_reset_rect(frame, settings.rois['reset'])
            if do_reset and reset_hint is not None:
                # The confirmed button is tiny compared with the full dialog.
                # Revalidate it on every new image without a costly wide search.
                hl, ht, hr, hb = reset_hint
                search_rect = (max(0, hl-offset[0]-8), max(0, ht-offset[1]-8),
                               min(frame.shape[1], hr-offset[0]+8),
                               min(frame.shape[0], hb-offset[1]+8))
            l, t, r, b = search_rect
            reset = frame[t:b, l:r] if do_reset else None
            windows = window_rectangles(frame) if do_windows else ()
            windows_done = time.monotonic()
            saved_reset = template_present(reset, templates.get("reset"), settings.thresholds.get("reset", .9))
            # Check the calibrated solid button first. An already identified
            # popup does not need another expensive full-screen button search.
            local_button = village_button_in(reset) if do_reset else None
            button = None
            if local_button is not None:
                button = (l+local_button[0], t+local_button[1], l+local_button[2], t+local_button[3])
            if button is None and do_windows:
                # Recognize a reset modal among window candidates without a
                # full-screen unframed button search or a cross-thread wait.
                central = tuple(rect for rect in windows if l <= (rect[0]+rect[2])/2 < r
                                and t <= (rect[1]+rect[3])/2 < b)
                button = reset_button(frame, central, allow_unframed=False)
            self.reset_button = None if button is None else (button[0]+offset[0], button[1]+offset[1],
                                                           button[2]+offset[0], button[3]+offset[1])
            reset_done = time.monotonic()
            chat = (chat_lines(extract(frame, settings.rois['messages'], offset)) if do_chat
                    else {'WHITE_CHAT': Counter(), 'PRIVATE_MESSAGE': Counter()})
            if do_chat and not any(chat.values()) and settings.rois['messages'] is not None:
                chat = chat_lines(extract(frame, roi_search_rect(settings.rois['messages'], frame, offset), offset))
            chat_done = time.monotonic()
            self._features = Features(
                chat,
                tuple(rect for rect in windows if not known_hud_rect(rect, settings)),
                button is not None or saved_reset,
                do_windows and any(template_present(frame, templates.get(name), settings.thresholds.get(name, .9))
                    for name in ("unexpected_window", "captcha")))
            self.last_timings = dict(windows_ms=(windows_done-features_started)*1000,
                                     reset_button_ms=(reset_done-windows_done)*1000,
                                     chat_ms=(chat_done-reset_done)*1000,
                                     known_window_ms=(time.monotonic()-chat_done)*1000)
            self.last_timings['reset_search_rect'] = search_rect if do_reset else None
        else:
            self.last_timings = dict(unchanged_image=True)
        features = self._features
        if features is None:
            return []
        result = []
        def emit(kind, message, stop=False, *, rect=None):
            key = kind
            last = self._last_sent.get(key)
            if last is not None and now-last < self.SETTLES[key]:
                return False
            self._last_sent[key] = now
            result.append(GameEvent(kind, message, time.time(), stop))
            if stop:
                self._critical_watch[kind] = message, rect
            return True

        if not self.running:
            self.last_channel2_diagnostics['reason'] = 'detector_not_running'
            watched = self._critical_watch.get("UNEXPECTED_WINDOW")
            self._baseline_windows = tuple(rect for rect in features.windows
                if watched is None or watched[1] is None or not same_rect(rect, watched[1]))
            self._remember_chat(features.chat)
            return result

        initial_scan, self._initial_scan = self._initial_scan, False

        if do_channel2:
            channel2 = state.channel2
            edge_tolerance = self.last_channel2_diagnostics['within_edge_tolerance']
            partial_channel2 = self.last_channel2_diagnostics['valid'] and channel2 < 99 and not edge_tolerance
            confirmed = (initial_scan and partial_channel2) or self._confirmed('channel2', partial_channel2, now, delay=.25)
            if not self.last_channel2_diagnostics['valid']:
                reason = 'invalid_measurement'
            elif edge_tolerance:
                reason = 'within_edge_tolerance'
            elif not partial_channel2:
                reason = 'at_or_above_threshold'
            elif not confirmed:
                reason = 'confirmation_pending'
            elif emit('CHANNEL2_DROP', f'Channel 2 below threshold: {channel2:.1f}%. Check calibration.'):
                reason = 'event_candidate'
            else:
                reason = 'settle'
            self.last_channel2_diagnostics.update(reason=reason, initial_scan=initial_scan,
                confirmation_elapsed=(max(0., now-self._stable['channel2']) if 'channel2' in self._stable else 0.))

        if not do_chat:
            pass
        elif not self._chat_initialized:
            self._remember_chat(features.chat)
        else:
            for kind in ("PRIVATE_MESSAGE", "WHITE_CHAT"):
                visible = features.chat[kind]
                if kind == "WHITE_CHAT" and not settings.include_white_chat:
                    self._chat_seen[kind] |= visible
                    self._chat_pending.pop(kind, None)
                    continue
                new = visible-self._chat_seen[kind]
                if not new:
                    self._chat_pending.pop(kind, None)
                    continue
                key = tuple(sorted(new.items()))
                pending = self._chat_pending.get(kind)
                if not initial_scan and (pending is None or pending[0] != key):
                    self._chat_pending[kind] = key, now
                elif initial_scan or now-pending[1] >= .15:
                    label = "Purple sensor change" if kind == "PRIVATE_MESSAGE" else "Light sensor change"
                    emit(kind, label+f" · new lines: {sum(new.values())}")
                    self._chat_seen[kind] |= visible
                    self._chat_pending.pop(kind, None)
            self._remember_chat({k: Counter() for k in features.chat})

        if do_reset and ((initial_scan and features.reset) or self._confirmed("reset", features.reset, now)):
            emit("RESET", "Reset window detected. Routine stopped.", True)
        if (initial_scan and features.known_window) or self._confirmed("known_window", features.known_window, now):
            emit("UNEXPECTED_WINDOW", "Window sample detected. Manual review required.", True)
        pending = []
        for rect in features.windows:
            if any(same_rect(rect, old) for old in self._baseline_windows):
                continue
            previous = next((item for item in self._window_pending if same_rect(item[0], rect)), None)
            since = now if previous is None else previous[1]
            if initial_scan or now-since >= .25:
                if not features.reset and not features.known_window:
                    emit("UNEXPECTED_WINDOW", f"Window frame and controls detected: {rect}. Manual review required.", True, rect=rect)
            pending.append((rect, since))
        self._window_pending = pending
        self.last_timings['window_candidates'] = len(features.windows)
        self.last_timings['window_confirmation_ms'] = (
            max(0., now-min(item[1] for item in pending))*1000 if pending else 0.)
        self._repeat_critical(features, now, emit)
        return result

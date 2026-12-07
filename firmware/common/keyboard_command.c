#include "keyboard_command.h"
#include <string.h>

_Static_assert(sizeof(keyboard_report_t) == 8, "Keyboard input report must be eight bytes");

line_result_t command_line_feed(command_line_t *line, unsigned char ch) {
    if (ch == '\n' || ch == '\r') {
        const bool invalid = line->discard;
        const size_t count = line->used;
        line->text[count] = '\0';
        line->used = 0;
        line->discard = false;
        if (invalid) return LINE_INVALID;
        return count ? LINE_READY : LINE_NONE;
    }
    if (line->discard) return LINE_NONE;
    if ((ch < 32 && ch != '\t') || ch > 126 || line->used == sizeof(line->text) - 1) {
        line->discard = true;
        return LINE_NONE;
    }
    line->text[line->used++] = (char)ch;
    return LINE_NONE;
}

static const char *skip_space(const char *p) {
    while (*p == ' ' || *p == '\t') ++p;
    return p;
}

bool keyboard_parse_command(const char *line, keyboard_command_t *command) {
    const char *p = skip_space(line);
    const char *start = p;
    while (*p && *p != ' ' && *p != '\t') ++p;
    const size_t length = (size_t)(p - start);
    if (length == 4 && memcmp(start, "DOWN", 4) == 0) command->kind = CMD_DOWN;
    else if (length == 2 && memcmp(start, "UP", 2) == 0) command->kind = CMD_UP;
    else if (length == 5 && memcmp(start, "ALLUP", 5) == 0) command->kind = CMD_ALLUP;
    else if (length == 11 && memcmp(start, "RELEASE_ALL", 11) == 0) command->kind = CMD_ALLUP;
    else if (length == 4 && memcmp(start, "PING", 4) == 0) command->kind = CMD_PING;
    else if (length == 4 && memcmp(start, "LEDS", 4) == 0) command->kind = CMD_LEDS;
    else return false;
    p = skip_space(p);
    if (command->kind != CMD_DOWN && command->kind != CMD_UP) return *p == '\0';
    // Protocol v0.4: keycodes are HEX, with an optional 0x prefix.
    const unsigned base = 16;
    unsigned value = 0, digits = 0;
    if (p[0] == '0' && (p[1] == 'x' || p[1] == 'X')) p += 2;
    while (*p && *p != ' ' && *p != '\t') {
        unsigned digit;
        if (*p >= '0' && *p <= '9') digit = (unsigned)(*p - '0');
        else if (*p >= 'a' && *p <= 'f') digit = (unsigned)(*p - 'a') + 10;
        else if (*p >= 'A' && *p <= 'F') digit = (unsigned)(*p - 'A') + 10;
        else return false;
        if (digit >= base || value > (255 - digit) / base) return false;
        value = value * base + digit;
        ++digits;
        ++p;
    }
    // 0..3 are reserved/error usages; E0..E7 are the eight modifier keys.
    if (!digits || value < 4 || value > 0xE7 || *skip_space(p)) return false;
    command->keycode = (uint8_t)value;
    return true;
}

static bool held(const keyboard_state_t *state, unsigned key) {
    return (state->held[key / 8] & (1u << (key % 8))) != 0;
}

bool keyboard_timed_out(const keyboard_state_t *state, uint32_t now, uint32_t last_command, uint32_t timeout) {
    if ((uint32_t)(now - last_command) < timeout) return false;
    for (unsigned i = 0; i < sizeof(state->held); ++i) if (state->held[i]) return true;
    return false;
}

bool keyboard_build_report(const keyboard_state_t *state, bool button_a, keyboard_report_t *report) {
    memset(report, 0, sizeof(*report));
    for (unsigned i = 0; i < 8; ++i) if (held(state, 0xE0 + i)) report->modifier |= (uint8_t)(1u << i);
    unsigned count = 0;
    for (unsigned key = 4; key < 0xE0; ++key) {
        if (held(state, key) || (key == 4 && button_a)) {
            if (count == 6) {
                memset(report->keycode, 1, sizeof(report->keycode)); // HID ErrorRollOver
                return false;
            }
            report->keycode[count++] = (uint8_t)key;
        }
    }
    return true;
}

bool keyboard_apply_command(keyboard_state_t *state, keyboard_command_t command, bool button_a) {
    if (command.kind == CMD_ALLUP) { memset(state, 0, sizeof(*state)); return true; }
    if (command.kind != CMD_DOWN && command.kind != CMD_UP) return false;
    if (command.keycode < 4 || command.keycode > 0xE7) return false;
    const unsigned index = command.keycode / 8;
    const uint8_t mask = (uint8_t)(1u << (command.keycode % 8));
    const uint8_t previous = state->held[index];
    if (command.kind == CMD_DOWN) state->held[index] |= mask;
    else state->held[index] &= (uint8_t)~mask;
    keyboard_report_t report;
    if (command.kind == CMD_DOWN && !keyboard_build_report(state, button_a, &report)) {
        state->held[index] = previous;
        return false;
    }
    return true;
}

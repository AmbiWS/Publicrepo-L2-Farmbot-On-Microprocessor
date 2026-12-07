"""Shared display labels; persisted configuration keys remain compatible."""

ROI_LABELS = {
    "zone_name": "Zone A Name",
    "anchor": "Anchor",
    "marker_panel": "Marker Panel", "marker_status": "Marker Status",
    "channel1": "Channel 1", "channel2": "Channel 2", "channel3": "Channel 3",
    "zone": "Zone A", "zone_channel1": "Zone A Level", "zones": "Zone C",
    "trigger_bar": "Trigger Panel", "messages": "Zone B", "reset": "Reset Sensor",
    "mouse": "Motion Sensor", "click": "Action Sensor",
}
ROI_IDS = {
    "zone_name": "ZoneAName",
    "anchor": "Anchor",
    "marker_panel": "PanelB", "marker_status": "StatusB",
    "channel1": "Channel1", "channel2": "Channel2", "channel3": "Channel3",
    "zone": "ZoneA", "zone_channel1": "ZoneALevel", "zones": "ZoneC",
    "trigger_bar": "TriggerPanel", "messages": "ZoneB", "reset": "ResetSensor",
    "mouse": "MotionSensor", "click": "ActionSensor",
}


def roi_label(name):
    return ROI_LABELS.get(name, "Sensor")

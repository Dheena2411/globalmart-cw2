"""Check each Stream Analytics window file and log an alert when satisfaction is low.

The alert threshold comes from the coursework brief. It is not a real business policy.
The events behind these windows are SIMULATED.
"""
import json
import logging

import azure.functions as func

ALERT_THRESHOLD = 0.0
REQUIRED = ("category", "window_end", "EventVolume", "AvgMetricValue", "MaxLatencyMs")

app = func.FunctionApp()


def check_windows(text):
    """Return (windows, bad_lines). Each window gets an "alert" value of True or False."""
    windows, bad_lines = [], []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            window = {name: row[name] for name in REQUIRED}
            window["alert"] = float(row["AvgMetricValue"]) < ALERT_THRESHOLD
            windows.append(window)
        except (ValueError, KeyError, TypeError) as error:
            bad_lines.append({"line": number, "error": type(error).__name__})
    return windows, bad_lines


@app.function_name(name="validate_window")
@app.blob_trigger(arg_name="blob", path="streaming-sink/{name}",
                  connection="SinkStorage", source="EventGrid")
def validate_window(blob: func.InputStream):
    windows, bad_lines = check_windows(blob.read().decode("utf-8-sig"))

    for window in windows:
        if window["alert"]:
            logging.warning("LOW_SATISFACTION_ALERT %s", json.dumps(window))
    for bad in bad_lines:
        logging.error("INVALID_WINDOW %s", json.dumps({"file": blob.name, **bad}))

    logging.info("WINDOW_FILE_CHECKED %s", json.dumps({
        "file": blob.name,
        "windows": len(windows),
        "alerts": sum(w["alert"] for w in windows),
        "invalid": len(bad_lines),
        "threshold": ALERT_THRESHOLD,
    }))

-- 10-second summary of the SIMULATED shopping events, per category
SELECT
    category,
    System.Timestamp() AS window_end,
    COUNT(*) AS EventVolume,
    AVG(CAST(metric_value AS float)) AS AvgMetricValue,
    MAX(CAST(latency_ms AS bigint)) AS MaxLatencyMs
INTO [sinkoutput]
FROM [eventinput] TIMESTAMP BY event_timestamp
GROUP BY category, TUMBLINGWINDOW(second, 10)

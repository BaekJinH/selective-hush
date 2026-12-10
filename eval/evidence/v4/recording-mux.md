# YouTube capture timing

The live capture sampled 30.5 seconds of browser activity. Its initial MP4 mux measured 29.950 seconds of video at 20 fps and 29.992 seconds of recorded post-gain audio. The delivered film adds one copy of the last observed video frame, bringing the video and container to 30.000 seconds. The AAC packet stream is bit-identical. The last 8 milliseconds contain video only. The simultaneous events listed in [recording.json](recording.json) occur in the original capture interval.

| Measurement | SHA-256 |
|---|---|
| Initial mux, `work/r4-youtube-as-muxed.mp4` on the QA machine | `dfb90a4d24452ceb9c747c111e3197b1cf1df362453cb30d29d78163afa7c66b` |
| Delivered MP4 | `b1c354985e5a542d971143165d24562e9b950da8f54c0d44be371be614aa5881` |
| FFmpeg AAC streamhash with stream copy, both files | `2e31c4d725d0fe0d0e05be71605672113f309231d652d3c1fe2c1d946f02c3cc` |

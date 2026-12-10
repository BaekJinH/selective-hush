# YAMNet adapter

The worker classifies 15,600 samples of 16 kHz mono audio every 1,600 samples. The model file and both WASM variants are staged locally during build. Both the browser adapter and headless evaluator use the maximum mapped class score from the 521-way output. They also classify the global maximum label as speech, music, or other. Ties resolve to the lowest model index.

`src/families.json` is the transitive closure of the AudioSet Speech (/m/09x0r) and Music (/m/04rlf) roots intersected by MID with the 521 YAMNet labels. Speech includes six supported labels. Music includes 149. For example, Conversation and Narration belong to Speech; Screaming remains outside that subtree. Bass guitar and Choir belong to Music. The release build checks each family member's index and display name against the label map embedded in the bundled model.

Generated on 2026-11-06 from the [AudioSet ontology](https://github.com/audioset/ontology/blob/master/ontology.json) (SHA-256 `9c685f4403eecc3ca9be37fd7285cf212feaaea6ff7229d3e7ca89e0d1f2d15d`) and [TensorFlow's YAMNet class map](https://github.com/tensorflow/models/blob/master/research/audioset/yamnet/yamnet_class_map.csv) (SHA-256 `cdf24d193e196d9e95912a2667051ae203e92a2ba09449218ccb40ef787c6df2`).

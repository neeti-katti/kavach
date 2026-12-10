# Device detector model

`device-detector-480.onnx` is Ultralytics YOLOv8n trained on Open Images V7 (`yolov8n-oiv7.pt`, Ultralytics assets
release v8.4.0), exported with Ultralytics 8.4.232 to ONNX (opset 17, 480 x 480 input, simplified, float32).

Licence: AGPL-3.0 (Ultralytics). Approved for Kavach on 2026-12-10.

Kavach reads four of its 601 classes: Mobile phone (339), Tablet computer (516), Camera (82), Binoculars (48).
The model runs in the officer's browser (ONNX Runtime Web, WebAssembly). Frames are not sent anywhere for detection.

Regenerate:

```bash
pip install ultralytics onnx onnxslim
python -c "from ultralytics import YOLO; YOLO('yolov8n-oiv7.pt').export(format='onnx', imgsz=480, opset=17, simplify=True)"
```

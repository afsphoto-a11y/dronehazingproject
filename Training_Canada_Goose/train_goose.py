from ultralytics import YOLO

model = YOLO("yolov8n.pt")  # downloads the pretrained nano checkpoint automatically
model.train(
    data="data.yaml",
    epochs=50,
    imgsz=640,
    project="runs",
    name="canada_goose_yolov8n",
)
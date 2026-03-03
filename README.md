# Aithon Platform
python scripts/test_crop_pipeline.py "What_Advanced_Knowledge_Did_the_Ancient_Egyptians_Have_720P.mp4" --output test_output/

python scripts/test_crop_pipeline.py What_Advanced_Knowledge_Did_the_Ancient_Egyptians_Have_720P.mp4 --start 30 --end 90  --output test_output_1/ --interval 2.


python scripts/test_face_segments/detect.py C:\Users\girun\OneDrive\Desktop\Aithon Labs\INPUT_VIDS\JRE.mp4 --save-frames

python scripts/test_face_segments/detect.py INPUT_VIDS\JRE.mp4 --save-frames

python scripts/test_face_segments/render.py INPUT_VIDS/JRE.mp4 face_test_output/JRE/face_data.json --variant vertical --variant square --clip-start 5 --clip-end 30


  How to use

  Step 1 — Run detection on your video:
  python scripts/test_face_segments/detect.py path/to/video.mp4 --save-frames

  This prints a sample table + segment list + ASCII timeline, then saves face_test_output/<video_name>/face_data.json. With --save-frames you also get the extracted JPEG frames so you can visually     
  verify what the detector saw.

  Step 2 — Render variants:
  python scripts/test_face_segments/render.py path/to/video.mp4 \
      face_test_output/<video_name>/face_data.json \
      --variant vertical --variant square \
      --clip-start 5 --clip-end 30

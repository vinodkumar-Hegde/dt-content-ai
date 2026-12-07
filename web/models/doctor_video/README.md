# Natural doctor avatar: video clips

Put four short clips per tutor here and list them in `manifest.json`. The app then shows the real
person instead of the illustrated doctor. With no manifest, the illustrated doctor is used.

    doctor_video/
      manifest.json
      female/ idle.mp4  listen.mp4  think.mp4  speak.mp4
      male/   idle.mp4  listen.mp4  think.mp4  speak.mp4

manifest.json:

    {"female": {"idle": "idle.mp4", "listen": "listen.mp4", "think": "think.mp4", "speak": "speak.mp4"},
     "male":   {"idle": "idle.mp4", "listen": "listen.mp4", "think": "think.mp4", "speak": "speak.mp4"}}

`idle` and `speak` are required; `listen` and `think` fall back to `idle`.

## Filming guide (10 minutes with a phone on a tripod)

- Portrait framing, head and shoulders, white coat and stethoscope, plain light background, soft even light.
- Camera at eye level, locked off. The doctor stays in the same position for all four clips.
- Each clip 8 to 12 seconds, starting and ending in the same neutral pose so it loops without a jump.
  - **idle**: looking at the camera, relaxed, a slight smile, natural blinking, mouth closed.
  - **listen**: the same, with a small attentive nod or two.
  - **think**: eyes up and to the side, a slight head tilt, then back.
  - **speak**: talking continuously to the camera about anything, in a calm teaching manner.
- Export 720 x 900 (or any 4:5 portrait), H.264 MP4, no audio, about 1 to 2 MB per clip.

While the tutor speaks, the app shows `speak` when there is voice and `idle` in the pauses, so the mouth
moves with the speech rhythm. It is not word-accurate lip-sync.

Only use footage of people who have agreed to appear as the tutor.

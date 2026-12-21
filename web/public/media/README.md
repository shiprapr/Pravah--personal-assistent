# Background video

Put the deep-sea background clip here. It is not in git, because the stock clip's licence
does not allow re-publishing the file itself.

Expected files (the app uses the first one the browser can play):

- `deep-sea.webm` (VP9)
- `deep-sea.mp4` (H.264)
- `deep-sea-poster.jpg` (first frame, shown while the video loads)

Without these files the app still works, on a plain deep-blue background.
To use your own clip, convert it with ffmpeg:

    ffmpeg -i my-clip.mp4 -an -c:v libx264 -crf 26 -movflags +faststart deep-sea.mp4
    ffmpeg -i my-clip.mp4 -an -c:v libvpx-vp9 -b:v 0 -crf 38 deep-sea.webm
    ffmpeg -ss 3 -i my-clip.mp4 -frames:v 1 deep-sea-poster.jpg

"""HAYAT's face: a rigged 3D head built from her reference photos, animated from her real speech and state.

* build_fit.py  fitting the head model to the photos (one shape for all of them, a pose for each)
* build.py      making the asset from data/avatar/references (scripts/build_avatar.py runs it)
* asset.py      the built face (geometry, expression channels, textures) and where it lives
* renderer.py   drawing a pose with OpenGL, off screen, on whichever graphics chip is not the brain's
* visemes.py    mouth shapes for speech and how one runs into the next
* animation.py  what the face does over time: speech, blinks, gaze, head movement, mood, the viewer's pointer

The link from the speaking voice is app/avatar_speech.py; the view in the main window is app/gui_face.py.
The head model is ICT-FaceKit (MIT). Nothing here needs a network, a browser or a paid service.
"""

"""Speaker similarity of each file to a reference recording (Resemblyzer, CPU), printed as a JSON list.

Run by the app in its own venv: python -I speaker_similarity.py reference.wav take1.wav take2.wav ...
"""

import json
import sys

import numpy as np
from resemblyzer import VoiceEncoder, preprocess_wav

encoder = VoiceEncoder("cpu", verbose=False)
ref = encoder.embed_utterance(preprocess_wav(sys.argv[1]))
print(json.dumps([round(float(np.dot(ref, encoder.embed_utterance(preprocess_wav(f)))), 3) for f in sys.argv[2:]]))

"""Lightweight deterministic lexical vectors for RAM-constrained hosting."""
import hashlib
import math
import re

def hash_vectors(texts, dimensions=1024):
    vectors=[]
    for text in texts:
        words=re.findall(r"\b\w+\b",text.lower())
        features=words+[a+" "+b for a,b in zip(words,words[1:])]
        vector=[0.0]*dimensions
        for feature in features:
            h=int.from_bytes(hashlib.blake2b(feature.encode(),digest_size=8).digest(),"big")
            vector[h%dimensions] += 1 if h>>63 else -1
        norm=math.sqrt(sum(x*x for x in vector)) or 1
        vectors.append([x/norm for x in vector])
    return vectors

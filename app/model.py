LABELS = ["access", "cards", "fraud", "payments"]
MAX_LENGTH = 500
SEED = 42
REVIEW_CONFIDENCE = 0.55


def validate_text(text):
    if not isinstance(text, str):
        raise ValueError("Text must be a string")
    if len(text) > MAX_LENGTH:
        raise ValueError(f"Text must be at most {MAX_LENGTH} characters")
    cleaned = text.strip()
    if not cleaned:
        raise ValueError("Text must not be empty")
    return cleaned


def build_model(variant):
    from sklearn.dummy import DummyClassifier
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import FeatureUnion, Pipeline

    word = TfidfVectorizer(ngram_range=(1, 1), sublinear_tf=True)
    if variant == "baseline":
        features = word
    elif variant == "candidate":
        features = FeatureUnion([
            ("word", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)),
            ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5),
                                     sublinear_tf=True)),
        ])
    elif variant == "degraded":
        return Pipeline([
            ("features", word),
            ("classifier", DummyClassifier(strategy="most_frequent")),
        ])
    else:
        raise ValueError(f"Unknown variant: {variant}")
    return Pipeline([
        ("features", features),
        ("classifier", LogisticRegression(C=8.0, max_iter=500, random_state=SEED)),
    ])


def predict(model, text):
    text = validate_text(text)
    probabilities = model.predict_proba([text])[0]
    index = int(probabilities.argmax())
    confidence = float(probabilities[index])
    return {"category": str(model.classes_[index]),
            "confidence": round(confidence, 4),
            "manual_review": confidence < REVIEW_CONFIDENCE}

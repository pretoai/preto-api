"""ML-based recommendation confidence scorer."""

import numpy as np
from sklearn.ensemble import GradientBoostingClassifier

from app.services.ml.base import MLModel


class RecommendationScorer(MLModel):
    """Scores recommendations based on historical accept/dismiss patterns."""

    def __init__(self):
        super().__init__("recommendation_scorer", "1.0")
        self._default_confidence = 0.5
        self._type_categories: list[str] = []

    def train(self, data: list[dict]) -> dict:
        """Train on historical recommendation outcomes.

        data: list of dicts with keys:
            - estimated_savings_cents_monthly: int
            - estimated_savings_percentage: float
            - type: str (recommendation type)
            - implementation_difficulty: str (easy/medium/hard)
            - accepted: bool (True if implemented, False if dismissed)
        """
        if not data or len(data) < 10:
            return {"status": "insufficient_data", "samples": len(data) if data else 0}

        # Build type categories from training data
        self._type_categories = sorted({d.get("type", "") for d in data})

        X = self._featurize(data)
        y = np.array([1 if d["accepted"] else 0 for d in data])

        self._model = GradientBoostingClassifier(
            n_estimators=50, max_depth=3, random_state=42
        )
        self._model.fit(X, y)
        self._is_trained = True

        accuracy = self._model.score(X, y)
        return {"status": "trained", "samples": len(data), "accuracy": round(accuracy, 3)}

    def predict(self, data: list[dict]) -> list[float]:
        """Predict acceptance probability for recommendations."""
        if not self._is_trained:
            return [self._default_confidence] * len(data)

        X = self._featurize(data)
        probabilities = self._model.predict_proba(X)[:, 1]
        return probabilities.tolist()

    def score_and_rank(self, recommendations: list[dict]) -> list[dict]:
        """Score and rank recommendations by predicted acceptance probability."""
        if not recommendations:
            return []

        scores = self.predict(recommendations)
        for rec, score in zip(recommendations, scores, strict=False):
            rec["confidence_score"] = round(score, 3)

        # Sort by confidence * savings (utility score)
        return sorted(
            recommendations,
            key=lambda r: r.get("confidence_score", 0.5) * r.get("estimated_savings_cents_monthly", 0),
            reverse=True,
        )

    def _featurize(self, data: list[dict]) -> np.ndarray:
        """Convert recommendation dicts to feature matrix."""
        difficulty_map = {"easy": 0, "medium": 1, "hard": 2}

        # Use stored type categories if trained, otherwise build from data
        if self._type_categories:
            type_categories = self._type_categories
        else:
            type_categories = sorted({d.get("type", "") for d in data})
        type_map = {t: i for i, t in enumerate(type_categories)}

        features = []
        for d in data:
            features.append([
                d.get("estimated_savings_cents_monthly", 0) / 100,  # Normalize to dollars
                d.get("estimated_savings_percentage", 0),
                difficulty_map.get(d.get("implementation_difficulty", "medium"), 1),
                type_map.get(d.get("type", ""), 0),
            ])
        return np.array(features)

import warnings

import numpy as np
from scipy.spatial.distance import cdist
from sklearn.cluster import OPTICS

from .rules import OPTICS_MAX_EPS, OPTICS_MIN_CLUSTER_SIZE, OPTICS_MIN_SAMPLES


def optics_model(xi):
    return OPTICS(
        min_samples=OPTICS_MIN_SAMPLES,
        min_cluster_size=OPTICS_MIN_CLUSTER_SIZE,
        max_eps=OPTICS_MAX_EPS,
        xi=xi,
        n_jobs=1,
    )


def fit_clusters(scaled, xi):
    """在给定（已缩放）试带上拟合 OPTICS，返回标签与各非噪声簇成员索引。"""
    model = optics_model(xi)
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="All reachability values are inf.*", category=UserWarning)
        warnings.filterwarnings("ignore", message="divide by zero encountered in divide", category=RuntimeWarning)
        labels = model.fit_predict(scaled)
    clusters = {int(label): np.flatnonzero(labels == label) for label in np.unique(labels) if label >= 0}
    if not clusters:
        raise ValueError("未提取到至少 12 条的稳定工况。请检查试带密度或调整 xi 后重算。")
    return labels, clusters


def medoid(vectors, members):
    points = vectors[members]
    return int(members[np.argmin(cdist(points, points).sum(axis=1))])

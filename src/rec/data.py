"""Загрузка и разбиение датасета MovieLens (ml-latest-small)."""
import numpy as np
import pandas as pd

COLS = ["user_id", "item_id", "rating", "timestamp"]


def load_ratings(data_dir: str = "data/ml-latest-small") -> pd.DataFrame:
    """Загружает ratings.csv с колонками COLS и dtypes int/int/float/int."""
    df = pd.read_csv(
        f"{data_dir}/ratings.csv",
        names=COLS,
        header=0,
        dtype={
            "user_id": np.int64,
            "item_id": np.int64,
            "rating": np.float64,
            "timestamp": np.int64,
        },
    )
    return pd.DataFrame(df.loc[:, COLS]).copy()


def load_items(data_dir: str = "data/ml-latest-small") -> pd.DataFrame:
    """Загружает movies.csv: item_id:int, title:str, genres:str (жанры через '|')."""
    df = pd.read_csv(
        f"{data_dir}/movies.csv",
        header=0,
        names=["item_id", "title", "genres"],
        dtype={"item_id": np.int64, "title": str, "genres": str},
    )
    return pd.DataFrame(df.loc[:, ["item_id", "title", "genres"]]).copy()


def train_test_split_ratings(
    ratings: pd.DataFrame,
    test_size: float = 0.2,
    seed: int = 42,
    min_user_ratings: int = 5,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Per-user случайный сплит с фиксированным seed.

    Пользователи с fewer than min_user_ratings оценками целиком остаются
    в train. Воспроизводимо: одинаковый seed → одинаковый сплит.
    """
    rng = np.random.default_rng(seed)
    test_idx: list[int] = []
    for _, group in ratings.groupby("user_id", sort=False):
        if len(group) < min_user_ratings:
            continue
        n_test = max(1, int(round(len(group) * test_size)))
        test_idx.extend(int(i) for i in rng.choice(group.index.to_numpy(), size=n_test, replace=False))
    test_mask = ratings.index.isin(test_idx)
    train = pd.DataFrame(ratings.loc[~test_mask]).copy()
    test = pd.DataFrame(ratings.loc[test_mask]).copy()
    return train, test

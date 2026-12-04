import shutil

from .config import BASE_DIR, DATA_DIR


def prepare_data_directory(base_dir=BASE_DIR, data_dir=DATA_DIR):
    """Copy legacy folders once, retaining originals and never overwriting new data."""
    data_dir.mkdir(parents=True, exist_ok=True)
    for name in ("save_json", "survey_responses"):
        source = base_dir / name
        destination = data_dir / name
        if not destination.exists():
            if source.is_dir():
                # A failed copy must not look like a completed migration next time.
                staging = data_dir / f".{name}_migration"
                if staging.exists():
                    raise RuntimeError(f"データ移行が未完了です。内容を確認してください: {staging}")
                shutil.copytree(source, staging)
                staging.rename(destination)
            else:
                destination.mkdir()

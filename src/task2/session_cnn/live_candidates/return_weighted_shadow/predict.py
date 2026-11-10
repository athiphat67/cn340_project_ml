from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[5]))
from src.task2.session_cnn.predict_return_weighted_shadow import main

if __name__ == '__main__':
    main()

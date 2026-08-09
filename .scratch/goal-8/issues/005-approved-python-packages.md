# 005 — 受控 Python 資料工具

**What to build:** 使用者的程式題可使用 NumPy、pandas、SciPy、scikit-learn；如需額外輕量套件，僅能透過核准來源與鎖定版本安裝，且不能帶來網路或大型深度學習框架。

**Blocked by:** 001 — 隔離 Python 執行基座.

**Status:** completed

- [x] 指定資料工具能在隔離執行環境中使用。
- [x] 受控安裝僅接受允許套件與固定版本，並記錄結果。
- [x] PyTorch、TensorFlow 等大型深度學習套件，以及未核准來源皆會被拒絕。

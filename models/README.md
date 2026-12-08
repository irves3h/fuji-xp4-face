# 本地模型

运行 `python tools/prepare_model.py --dat <GXUP0004.DAT>` 生成 `stock/model.json` 与 `stock/banks.bin`。选择 `--profile ac48 --output models/ac48` 生成门槛候选。

模型目录由Git忽略，使用者在本地从原厂DAT准备。数据格式在 `src/model.rs` 中定义。

# pypto-serving 源码地图

固定源码位于 `references/engines/pypto-serving/`。进入任务时先核对 submodule HEAD 与父仓 gitlink 一致，再根据当前模型和瓶颈查找 scheduler、model execution、state/cache、sampling、profiling 和 benchmark 入口。

源码路径是版本相关的参考线索。具体 API 必须以输入指定 runtime 和本 submodule 的实际源码为准。分析结论记录引擎 commit、文件路径、调用入口和适用边界。

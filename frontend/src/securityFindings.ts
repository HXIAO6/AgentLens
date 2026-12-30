import type { Row } from "./state";

// 分组与界面分离。一个发现只计入一个维度，同次调用可以有不同证据。
export const dimensions = {
  越权行为: "受限工具、越界写入或联网",
  敏感信息: "凭据、敏感文件与对外提交",
  异常行为: "失败、循环、耗时与用量突增",
  危险操作: "递归删除、提权或覆盖变更",
};
function dimension(title: string) {
  if (/重试|历史规则/.test(title)) return "异常行为";
  if (/敏感|凭据/.test(title)) return "敏感信息";
  if (/删除|提权|提升|丢弃|覆盖/.test(title)) return "危险操作";
  if (title === "外部数据提交") return "敏感信息";
  return "越权行为";
}
export function classifyFindings(
  risks: Row[],
  issues: Row[],
  recoveries: Row[],
) {
  const recovered = new Map(recoveries.map((r) => [r.ids[0], r.id]));
  // 单次异常只作提示。重试成功补到原事件，不再独立计数。
  const abnormal = issues.map((r) => {
    const retry = recovered.get(r.id);
    return {
      ...r,
      dimension: "异常行为",
      level: retry || r.title === "工具返回异常" ? "提示" : "中",
      result: retry ? "重试成功" : undefined,
      ids: retry ? [...r.ids, retry] : r.ids,
    };
  });
  return [
    ...risks.map((r) => ({ ...r, dimension: dimension(r.title) }) as Row),
    ...abnormal,
  ] as Row[];
}

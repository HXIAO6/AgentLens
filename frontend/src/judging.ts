// 云端发送与复评均需确认，确认后只提交固定编号
import { db, say } from "./state";
// 同款模型允许参评，单独提示评分偏差
export const sameJudgeModel = (models: string[]) =>
  models.some((n) =>
    ["deepseek-flash", "deepseek-v4-flash"].includes(
      n.trim().toLowerCase().split("/").pop()!,
    ),
  );
export function approveJudge(models: string[]) {
  if (!db.judge.configured) {
    say("请先到智能体配置填写裁判模型密钥");
    return false;
  }
  return confirm(
    (sameJudgeModel(models)
      ? "参评模型与裁判同款，评分可能有偏差。使用不同密钥也不会消除这种偏差。\n\n"
      : "") +
      "将把待评题目、参考答案、回答、工具参数和返回值发送到 DeepSeek 官方接口（api.deepseek.com），由 DeepSeek Flash 评分。存疑时可能追加一次复审，调用可能产生费用。确认继续？",
  );
}

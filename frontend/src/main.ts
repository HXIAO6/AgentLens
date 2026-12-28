// 全局错误提示由根组件显示
import { createApp } from "vue";
import App from "./App.vue";
import "./style.css";
import "./guide.css";
import { say } from "./state";
const app = createApp(App);
// 表单提交、网络错误统一反馈，保留用户未保存的输入
app.config.errorHandler = (err) =>
  say(
    err instanceof SyntaxError
      ? "JSON 格式错误，请检查文件"
      : err instanceof Error
        ? err.message
        : "操作未完成，请检查输入",
  );
app.mount("#app");

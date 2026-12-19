# 提案：全工具 DeepSeek API 接入

## 背景与目标

统一 LLM 出口为 DeepSeek（OpenAI 兼容），所有可智能增强的工具优先走 DeepSeek，失败/无 Key 时规则降级。

## 用法

`.env` 配置：

```
DEEPSEEK_API_KEY=sk-...
OPENAI_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-chat
```

也可填 `OPENAI_API_KEY`（与 DeepSeek key 二选一）。

## 覆盖工具

parse_resume / diagnose_resume / extract_skills / analyze_jd / match_resume_jd / build_gap_graph / gen_questions / score_answer / plan_mock_interview / estimate_salary / rewrite_resume / review_applications / profile_patch

## 边界

无 Key 全链路可规则跑；改写需用户确认才落库。

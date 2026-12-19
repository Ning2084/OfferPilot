# 提案：投递跟踪模块（application / S7）

## 背景与目标

主线收尾模块：**投递跟踪**——手动回填投递状态，按方向聚合进展，输出策略调整建议。

## 使用场景

1. 用户在 `/application` 登记公司/岗位/方向与状态（已投、已读、面试、挂、Offer）。  
2. 更新状态形成事件流；样本足够时给出方向权重建议。  
3. 对话「帮我复盘投递」走 Skill `application_review`。

## 拟采用方式

- 表 `applications`；API list/create/patch + review  
- Skill `application_review`；样本 &lt; 5 只出描述性统计  

## 边界

- 不做自动投递；不爬取投递站  

## 待确认

用户已指示「继续完成下一模块」——按本提案直接实现。

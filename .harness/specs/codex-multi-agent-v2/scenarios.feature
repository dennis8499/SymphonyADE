# revision 673b58ac5f7084881fc531e0c3a538980b33490291827835e124a44ddfafddec
Feature: Codex Multi-Agent V2 支援

  @TERM-001 @TERM-002 @REQ-1 @REQ-2 @REQ-4 @AC-01 @CLAIM-01 @CLAIM-02 @RULE-01 @RULE-02 @RULE-04 @PROBE-01 @PROBE-03 @PROBE-05 @PROBE-06 @DEC-01 @CASE-01
  Scenario: CASE-01　檢查風險「V2 預設意外開啟或留白寫成固定數字。」
    Given 開發者開啟一般 Codex 執行環境設定。
    And 輸入 JSON [null,null]
    When 使用完整開發範本並留白子 Agent 上限。
    Then multi_agent_v2=false，並無本層 concurrency key。
    And 預期 JSON ["valid",false,null,null]

  @TERM-001 @TERM-002 @REQ-1 @REQ-2 @AC-01 @CLAIM-01 @RULE-01 @RULE-02 @PROBE-01 @PROBE-05 @PROBE-06 @CASE-02
  Scenario: CASE-02　檢查風險「opt-in 勾選後被吞掉。」
    Given 開發者開啟一般 Codex 執行環境設定。
    And 輸入 JSON [true,null]
    When 啟用 V2 並留白上限。
    Then V2 設為 true，CLI 上限沿用預設。
    And 預期 JSON ["valid",true,null,null]

  @TERM-001 @TERM-002 @REQ-1 @REQ-4 @AC-01 @CLAIM-02 @RULE-01 @RULE-04 @PROBE-03 @PROBE-07 @DEC-03 @CASE-03
  Scenario: CASE-03　檢查風險「正整數值未被保留。」
    Given 開發者開啟一般 Codex 執行環境設定。
    And 輸入 JSON [true,2]
    When 啟用 V2 並輸入 2。
    Then CLI 上限為 2；SymphonyADE 任務並行值不變。
    And 預期 JSON ["valid",true,2,null]

  @TERM-001 @TERM-002 @REQ-1 @REQ-4 @AC-01 @CLAIM-02 @RULE-01 @RULE-04 @PROBE-07 @CASE-04
  Scenario: CASE-04　檢查風險「兩種並行限制被錯誤綁定。」
    Given 開發者開啟一般 Codex 執行環境設定。
    And 輸入 JSON [false,1]
    When V2 關閉但填入 CLI 子 Agent 上限 1。
    Then V2 保持關閉，子 Agent 上限獨立保留。
    And 預期 JSON ["valid",false,1,null]

  @TERM-001 @TERM-002 @REQ-1 @REQ-4 @AC-01 @CLAIM-02 @RULE-01 @RULE-04 @PROBE-03 @PROBE-07 @CASE-05
  Scenario: CASE-05　檢查風險「零被序列化為有效上限。」
    Given 開發者開啟一般 Codex 執行環境設定。
    And 輸入 JSON [true,0]
    When 填入 0。
    Then 在執行前拒絕且不保存本次設定。
    And 預期 JSON ["reject",false,null,null]

  @TERM-001 @TERM-002 @REQ-1 @REQ-4 @AC-01 @CLAIM-02 @RULE-01 @RULE-04 @PROBE-03 @PROBE-07 @CASE-06
  Scenario: CASE-06　檢查風險「負數被接受。」
    Given 開發者開啟一般 Codex 執行環境設定。
    And 輸入 JSON [true,-1]
    When 填入 -1。
    Then 在執行前拒絕且不保存本次設定。
    And 預期 JSON ["reject",false,null,null]

  @TERM-001 @TERM-002 @REQ-1 @REQ-4 @AC-01 @CLAIM-02 @RULE-01 @RULE-04 @PROBE-03 @PROBE-07 @CASE-07
  Scenario: CASE-07　檢查風險「文字數字被隱式轉換造成介面／TOML 差異。」
    Given 開發者開啟一般 Codex 執行環境設定。
    And 輸入 JSON [true,0.5]
    When 直接送入非整數型別。
    Then 拒絕輸入，無 TOML 寫入。
    And 預期 JSON ["reject",false,null,null]

  @TERM-001 @TERM-002 @REQ-1 @REQ-4 @AC-01 @CLAIM-02 @RULE-01 @RULE-04 @CASE-08
  Scenario: CASE-08　檢查風險「一般設定意外改變主任務併行數。」
    Given 開發者開啟一般 Codex 執行環境設定。
    And 輸入 JSON [false,null]
    When V2 關閉且 child limit 留白。
    Then V2 關閉、CLI 上限沿用預設、SymphonyADE 主任務並行設定完全不變。
    And 預期 JSON ["valid",false,null,null]

  @TERM-001 @TERM-002 @REQ-1 @REQ-4 @AC-01 @CLAIM-02 @RULE-01 @RULE-04 @CASE-22
  Scenario: CASE-22　檢查風險「A TOML/domain string may be silently coerced even though the stored setting contract requires an integer.」
    Given 開發者開啟一般 Codex 執行環境設定。
    And 輸入 JSON [true,"2"]
    When A string value "2" reaches settings parsing from TOML or a direct configuration caller.
    Then Reject the value before CLI validation and do not persist this settings change.
    And 預期 JSON ["reject",false,null,null]

  @TERM-001 @TERM-002 @REQ-1 @REQ-2 @AC-01 @CLAIM-01 @RULE-01 @RULE-02 @CASE-35
  Scenario: CASE-35　檢查風險「V2 may silently override an explicit agents.enabled=false setting or start without usable child-agent tools.」
    Given 開發者開啟一般 Codex 執行環境設定。
    And 輸入 JSON [true,null,false]
    When Advanced TOML explicitly sets features.multi_agent_v2=true and agents.enabled=false.
    Then Reject the incompatible configuration before CLI startup; agents.enabled remains false and child-agent tools are not automatically enabled. The product assertion separately compares the original Advanced TOML string before and after rejection and requires byte-for-byte equality.
    And 預期 JSON ["reject",false,null,false]

  @TERM-001 @REQ-3 @AC-02 @CLAIM-03 @RULE-01 @RULE-03 @CASE-09
  Scenario: CASE-09　檢查風險「V2 關閉時意外主動派工。」
    Given 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。
    And 輸入 JSON [false,true,true,false,false,false,false]
    When 工作適合平行但 V2 關閉且未明確要求。
    Then 主 Agent 自行完成。
    And 預期 JSON false

  @TERM-001 @REQ-3 @AC-02 @CLAIM-03 @CLAIM-04 @RULE-01 @RULE-03 @PROBE-02 @CASE-10
  Scenario: CASE-10　檢查風險「合格的獨立工作未被分派。」
    Given 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。
    And 輸入 JSON [true,true,true,false,false,false,false]
    When V2 開啟，兩項獨立有界工作。
    Then 可分派子 Agent，主任務等待並整合結果。
    And 預期 JSON true

  @TERM-001 @REQ-3 @AC-02 @CLAIM-03 @RULE-01 @RULE-03 @PROBE-02 @DEC-02 @CASE-11
  Scenario: CASE-11　檢查風險「共享寫入競爭及檔案覆蓋。」
    Given 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。
    And 輸入 JSON [true,true,true,true,false,false,false]
    When 兩項工作會寫入同一共享檔案。
    Then 不分派，留給主 Agent 協調寫入。
    And 預期 JSON false

  @TERM-001 @REQ-3 @AC-02 @CLAIM-03 @RULE-01 @RULE-03 @CASE-12
  Scenario: CASE-12　檢查風險「相依步驟被同時啟動。」
    Given 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。
    And 輸入 JSON [true,true,true,false,true,false,false]
    When 後續工作需等待前項輸出。
    Then 按相依順序由主 Agent 處理。
    And 預期 JSON false

  @TERM-001 @REQ-3 @AC-02 @CLAIM-03 @RULE-01 @RULE-03 @CASE-13
  Scenario: CASE-13　檢查風險「小型工作額外耗費 token 和協調時間。」
    Given 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。
    And 輸入 JSON [true,true,true,false,false,true,false]
    When 工作很短且分派成本不成比例。
    Then 由主 Agent 直接完成。
    And 預期 JSON false

  @TERM-001 @REQ-3 @AC-02 @CLAIM-03 @RULE-01 @RULE-03 @CASE-14
  Scenario: CASE-14　檢查風險「範圍不清的工作造成重疊探索。」
    Given 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。
    And 輸入 JSON [true,true,false,false,false,false,false]
    When 子工作沒有清楚交付邊界。
    Then 不分派，先由主 Agent 澄清或拆界。
    And 預期 JSON false

  @TERM-001 @REQ-3 @AC-02 @CLAIM-03 @CLAIM-04 @RULE-01 @RULE-03 @CASE-15
  Scenario: CASE-15　檢查風險「V2 關閉時明確且安全的要求被忽略。」
    Given 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。
    And 輸入 JSON [false,true,true,false,false,false,true]
    When 使用者明確要求對獨立唯讀工作分工但 V2 關閉。
    Then 保留原明確要求分工行為。
    And 預期 JSON true

  @TERM-001 @REQ-3 @AC-02 @CLAIM-03 @RULE-01 @RULE-03 @CASE-16
  Scenario: CASE-16　檢查風險「明確要求仍造成共享寫入競爭。」
    Given 主任務已接收工作，已有 V2 開關與是否明確要求分工的資訊。
    And 輸入 JSON [false,true,true,true,false,false,true]
    When 明確要求分工但子工作寫入同一檔案。
    Then 維持主 Agent 協調，不平行寫入。
    And 預期 JSON false

  @TERM-001 @TERM-002 @REQ-1 @AC-03 @CLAIM-05 @RULE-01 @CASE-17
  Scenario: CASE-17　檢查風險「child thread start event 被過濾。」
    Given Codex app-server 傳入帶 threadId 的通知。
    And 輸入 JSON ["collabAgentToolCall",true]
    When 收到子 Agent 呼叫開始事件。
    Then 工作活動顯示子 Agent 呼叫正在執行。
    And 預期 JSON ["agent","collabAgentToolCall"]

  @TERM-001 @TERM-002 @REQ-1 @AC-03 @CLAIM-05 @RULE-01 @CASE-18
  Scenario: CASE-18　檢查風險「子 Agent 完成狀態無法追查。」
    Given Codex app-server 傳入帶 threadId 的通知。
    And 輸入 JSON ["subAgentActivity",true]
    When 收到 subAgentActivity 完成事件。
    Then 工作活動顯示事件種類及完成狀態。
    And 預期 JSON ["agent","subAgentActivity"]

  @TERM-001 @TERM-002 @REQ-1 @AC-03 @CLAIM-05 @RULE-01 @PROBE-04 @CASE-19
  Scenario: CASE-19　檢查風險「任意 child event 被誤顯示成已知活動。」
    Given Codex app-server 傳入帶 threadId 的通知。
    And 輸入 JSON ["unknownChildEvent",true]
    When 收到未核實的 child-thread event type。
    Then 不把它冒充成受支援的子 Agent 活動。
    And 預期 JSON ["ignore"]

  @TERM-001 @TERM-002 @REQ-1 @AC-03 @CLAIM-05 @RULE-01 @PROBE-04 @CASE-20
  Scenario: CASE-20　檢查風險「既有主任務活動遭破壞。」
    Given Codex app-server 傳入帶 threadId 的通知。
    And 輸入 JSON ["commandExecution",false]
    When 收到主 thread 的一般 commandExecution。
    Then 沿用原本主任務活動處理。
    And 預期 JSON ["primary","commandExecution"]

  @TERM-001 @TERM-002 @REQ-1 @AC-03 @CLAIM-05 @RULE-01 @CASE-34
  Scenario: CASE-34　檢查風險「A child activity is persisted but omitted from the live workbench or differs after the history is reopened.」
    Given Codex app-server 傳入帶 threadId 的通知。
    And 輸入 JSON ["subAgentActivity",true]
    When Receive a verified subAgentActivity event for a child thread, then reopen the task history.
    Then Show the same concise child-agent activity kind and status in the live stream and history replay.
    And 預期 JSON ["agent","subAgentActivity"]

  @TERM-001 @TERM-002 @REQ-1 @AC-04 @CLAIM-06 @RULE-01 @CASE-21 @manual
  Scenario: CASE-21　檢查風險「standard」
    Given 工作區安裝某一個宣告支援版本的 Codex CLI。
    When 在宣告支援的 CLI 版本上檢查所有輸出的 multi-agent 設定（既有開關、V2 開關與子 Agent 上限），再觀測受控的獨立唯讀派工。
    Then 只有 strict-config 和實際子 Agent 生命週期事件都已證實的 CLI 版本才列為支援；若不支援，回報版本與拒絕原因且不可靜默降級。

  @TERM-002 @REQ-4 @AC-05 @CLAIM-07 @RULE-05 @PROBE-08 @CASE-23
  Scenario: CASE-23　檢查風險「The visible number text is passed through as a string instead of an integer.」
    Given The developer edits the child-agent limit in the visible Codex preferences form.
    And 輸入 JSON ["2",2]
    When Enter 2 in the child-agent limit number control.
    Then Save numeric integer 2 and read it back unchanged.
    And 預期 JSON ["valid",2]

  @TERM-002 @REQ-4 @AC-05 @CLAIM-07 @RULE-05 @PROBE-08 @CASE-24
  Scenario: CASE-24　檢查風險「Blank input becomes zero or a fixed limit instead of inheriting the CLI default.」
    Given The developer edits the child-agent limit in the visible Codex preferences form.
    And 輸入 JSON ["",null]
    When Clear the child-agent limit field.
    Then Remove this scope override and leave the CLI default in effect.
    And 預期 JSON ["valid",null]

  @TERM-002 @REQ-4 @AC-05 @CLAIM-07 @RULE-05 @PROBE-08 @CASE-25
  Scenario: CASE-25　檢查風險「Zero is stored as a usable limit.」
    Given The developer edits the child-agent limit in the visible Codex preferences form.
    And 輸入 JSON ["0",0]
    When Enter 0 in the child-agent limit field.
    Then Keep the entered text visible and do not save the settings.
    And 預期 JSON ["reject",null]

  @TERM-002 @REQ-4 @AC-05 @CLAIM-07 @RULE-05 @PROBE-08 @CASE-26
  Scenario: CASE-26　檢查風險「A negative child-agent limit is stored.」
    Given The developer edits the child-agent limit in the visible Codex preferences form.
    And 輸入 JSON ["-1",-1]
    When Enter -1 in the child-agent limit field.
    Then Keep the entered text visible and do not save the settings.
    And 預期 JSON ["reject",null]

  @TERM-002 @REQ-4 @AC-05 @CLAIM-07 @RULE-05 @PROBE-08 @CASE-27
  Scenario: CASE-27　檢查風險「A fractional UI number is rounded or truncated into a valid limit.」
    Given The developer edits the child-agent limit in the visible Codex preferences form.
    And 輸入 JSON ["0.5",0.5]
    When Enter 0.5. The browser reports valueAsNumber as 0.5, which must not be truncated into an integer.
    Then Keep the entered value visible and do not save the settings.
    And 預期 JSON ["reject",null]

  @TERM-002 @REQ-4 @AC-05 @CLAIM-07 @RULE-05 @PROBE-08 @CASE-28
  Scenario: CASE-28　檢查風險「The smallest positive integer is rejected at the lower boundary.」
    Given The developer edits the child-agent limit in the visible Codex preferences form.
    And 輸入 JSON ["1",1]
    When Enter 1 in the child-agent limit field.
    Then Save numeric integer 1 and read it back unchanged.
    And 預期 JSON ["valid",1]

  @TERM-002 @REQ-4 @AC-05 @CLAIM-07 @RULE-05 @PROBE-08 @CASE-29
  Scenario: CASE-29　檢查風險「A stale or incorrect parser result is saved even though it does not match the displayed numeric input.」
    Given The developer edits the child-agent limit in the visible Codex preferences form.
    And 輸入 JSON ["2",1]
    When The form value is 2 but the normalized integer supplied to save is 1.
    Then Reject the mismatched value and leave the existing setting unchanged.
    And 預期 JSON ["reject",null]

  @TERM-002 @REQ-4 @AC-05 @CLAIM-07 @RULE-05 @PROBE-08 @CASE-30
  Scenario: CASE-30　檢查風險「The largest JavaScript safe integer is incorrectly rejected.」
    Given The developer edits the child-agent limit in the visible Codex preferences form.
    And 輸入 JSON ["9007199254740991",9007199254740991]
    When Enter Number.MAX_SAFE_INTEGER in the child-agent limit field.
    Then Save the exact integer value and read it back unchanged.
    And 預期 JSON ["valid",9007199254740991]

  @TERM-002 @REQ-4 @AC-05 @CLAIM-07 @RULE-05 @PROBE-08 @CASE-31
  Scenario: CASE-31　檢查風險「A value beyond JavaScript safe-integer precision is rounded or stored inaccurately.」
    Given The developer edits the child-agent limit in the visible Codex preferences form.
    And 輸入 JSON ["9007199254740992",9007199254740992]
    When Enter the first integer above Number.MAX_SAFE_INTEGER.
    Then Keep the entered value visible and do not save the settings.
    And 預期 JSON ["reject",null]

  @TERM-002 @REQ-4 @AC-05 @CLAIM-07 @RULE-05 @PROBE-08 @CASE-32
  Scenario: CASE-32　檢查風險「A browser-valid whole-number representation is rejected even though the normalized value is exactly 2.」
    Given The developer edits the child-agent limit in the visible Codex preferences form.
    And 輸入 JSON ["2.0",2.0]
    When Enter 2.0 in the step-one child-agent limit control; valueAsNumber is 2.
    Then Save numeric integer 2 and read it back unchanged.
    And 預期 JSON ["valid",2]

  @TERM-002 @REQ-4 @AC-05 @CLAIM-07 @RULE-05 @PROBE-08 @CASE-33
  Scenario: CASE-33　檢查風險「IEEE-754 rounds a fractional DOM lexeme to 2, so parsed-number-only validation can silently accept the wrong value.」
    Given The developer edits the child-agent limit in the visible Codex preferences form.
    And 輸入 JSON ["2.0000000000000001",2.0]
    When Enter 2.0000000000000001; the browser reports valueAsNumber as 2.0 after numeric precision rounding.
    Then Reject the exact text/value mismatch, preserve the previous setting, and do not save.
    And 預期 JSON ["reject",null]

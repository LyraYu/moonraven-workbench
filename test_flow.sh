#!/bin/sh
# 自查：把整条流程走一遍，顺便确认两道关拦得住。在代码目录里运行：sh test_flow.sh
# 用一个临时的数据目录，不碰真的记录；只用假生成器，不联网、不花钱。
set -u
export WB_DATA="$(mktemp -d)" WB_OUT="$(mktemp -d)"
ok=0; bad=0
want() { # want <期望的退出码> <说明> <命令...>
  exp=$1; what=$2; shift 2
  "$@" >/dev/null 2>&1; got=$?
  if [ "$got" = "$exp" ]; then ok=$((ok+1)); echo "对  $what"; else bad=$((bad+1)); echo "错  $what（退出码 $got，应为 $exp）"; fi
}
W="${PYTHON:-python3} wb.py"
want 0 "导入任务表"                    $W import tasks_example.csv --project 绘本小黑鸟试验 --name 自查
want 1 "没预览就确认：拦住"            $W confirm 1
want 1 "没确认就生成：拦住"            $W run 1
want 0 "预览"                          $W preview 1
want 1 "预览了没确认就生成：拦住"      $W run 1
want 0 "确认"                          $W confirm 1
want 0 "生成"                          $W run 1
want 1 "没有待生成时再生成：拦住"      $W run 1
want 0 "第 1 条：留"                   $W decide 1 keep --note 可以
want 0 "第 2 条：重做"                 $W decide 2 redo --note 翅膀中段变黑
want 0 "第 3 条：不要"                 $W decide 3 drop
want 1 "已经审过的再审：拦住"          $W decide 1 drop
want 1 "重做的那条没重新确认就生成：拦住" $W run 1
want 0 "改提示词"                      $W edit 2 "翅膀一张开就能看到青花蓝和白花。"
want 1 "改完没预览就确认：拦住"        $W confirm 1
want 0 "重新预览"                      $W preview 1
want 0 "重新确认"                      $W confirm 1
want 0 "重做生成"                      $W run 1
want 0 "导出记录"                      $W record 1
n=$(find "$WB_OUT" -type f | wc -l)
if [ "$n" = 4 ]; then ok=$((ok+1)); echo "对  输出 4 个文件，重做没有盖掉第 1 次"; else bad=$((bad+1)); echo "错  输出文件数是 $n，应为 4"; fi
echo "通过 $ok 项，没过 $bad 项"
[ "$bad" = 0 ]

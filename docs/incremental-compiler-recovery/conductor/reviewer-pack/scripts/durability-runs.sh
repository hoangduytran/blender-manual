#!/bin/zsh
BF_DURABILITY=standard /bin/zsh /Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/partition-auth/run-measure.sh run11-standard > /Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/partition-auth/run11-standard.log 2>&1
BF_DURABILITY=strict /bin/zsh /Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/partition-auth/run-measure.sh run12-strict > /Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/partition-auth/run12-strict.log 2>&1
BF_DURABILITY=standard /bin/zsh /Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/partition-auth/run-measure.sh run13-standard > /Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/partition-auth/run13-standard.log 2>&1
BF_DURABILITY=strict /bin/zsh /Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/partition-auth/run-measure.sh run14-strict > /Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/partition-auth/run14-strict.log 2>&1
touch /Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/partition-auth/durability-runs.DONE

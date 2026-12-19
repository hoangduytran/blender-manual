#!/bin/zsh
# After 1857d2a0 (MO batch directory sync): standard and strict again, traced.
E=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE
for r in run29-standard:standard run30-strict:strict run31-standard:standard run32-strict:strict; do
  name=${r%%:*}; pol=${r##*:}
  BF_DURABILITY=$pol BF_DURABILITY_TRACE=$E/durability/syncs-$name.log /bin/zsh $E/partition-auth/run-measure.sh $name > $E/partition-auth/$name.log 2>&1
done
touch $E/partition-auth/durability-runs4.DONE

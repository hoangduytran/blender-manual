#!/bin/zsh
# After 65c9781d (sync pruning, first step): standard and strict again, traced.
E=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE
for r in run25-standard:standard run26-strict:strict run27-standard:standard run28-strict:strict; do
  name=${r%%:*}; pol=${r##*:}
  BF_DURABILITY=$pol BF_DURABILITY_TRACE=$E/durability/syncs-$name.log /bin/zsh $E/partition-auth/run-measure.sh $name > $E/partition-auth/$name.log 2>&1
done
touch $E/partition-auth/durability-runs3.DONE

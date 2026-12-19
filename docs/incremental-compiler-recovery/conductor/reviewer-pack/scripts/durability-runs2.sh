#!/bin/zsh
E=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE
for r in run20-standard:standard run21-strict:strict run22-standard:standard run23-strict:strict; do
  name=${r%%:*}; pol=${r##*:}
  BF_DURABILITY=$pol BF_DURABILITY_TRACE=$E/durability/syncs-$name.log /bin/zsh $E/partition-auth/run-measure.sh $name > $E/partition-auth/$name.log 2>&1
done
touch $E/partition-auth/durability-runs2.DONE

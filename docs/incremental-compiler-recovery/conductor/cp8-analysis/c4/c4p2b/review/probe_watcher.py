import os, sys
sys.path.insert(0, "tools")
os.environ["BF_MANAGED_BUILD"] = "1"
import launcher
from resources.managed_command import select
import incremental_build.warm_start as warm
from resources.static_assets import package_roots
def cfg(p):
    os.environ["IS_PILLING_REPEATABLE"] = p
    args = launcher._parse(["build", "--langs", "en vi", "--local"])
    select(args, launcher.PROJECT_ROOT, True)
    return launcher.resolve(args)
c1 = cfg("1"); codes = c1.language_codes
src = warm.inputs(c1, codes, package_roots())
print("pills=1 matches:", warm.matches(c1, codes, src))
c0 = cfg("0")
src0 = warm.inputs(c0, codes, package_roots())
print("pills=0 inputs equal:", src0 == src, "matches before announce:", warm.matches(c0, codes, src0))
launcher.announce(c0, write=True, verbose=False)   # what run_live does after its verified check
print("pills=0 matches after announce:", warm.matches(c0, codes, src0))

import sys; sys.path.insert(0, sys.argv[1] + '/tests/resources'); sys.path.insert(0, sys.argv[1] + '/tools')
import test_image_geometry as t
for site in sorted(t.geometry_sites(t.repository_sources())): print(site)

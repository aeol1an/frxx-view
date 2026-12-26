py.install_sources(
  '__init__.py',
  'radial.py',
  'quadmesh.pyi',
  subdir: 'frxxv/quadmesh',
  install_tag: 'runtime'
)

py.extension_module(
  'quadmesh',
  'quadmesh.cpp',
  dependencies: [pybind11_dep, threads_dep],
  subdir: 'frxxv/quadmesh',
  install: true,
  install_tag: 'runtime',
)

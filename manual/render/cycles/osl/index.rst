
*********************
Open Shading Language
*********************

`Open Shading Language (OSL) <https://github.com/AcademySoftwareFoundation/OpenShadingLanguage>`__
is a programmable shading system developed for advanced rendering engines.
It allows technical artists and developers to write custom shader code using a C-like scripting language.

In Blender, OSL can be used within Cycles to define custom surface, volume, and displacement shaders.
This gives users full control over shading behavior, enabling procedural effects, advanced lighting models,
and custom geometry-based material logic that may not be possible with built-in shader nodes alone.

Unlike node-based materials, OSL shaders are authored as text scripts using Blender's internal
:doc:`Text Editor </editors/text_editor>` or loaded from external `.osl` or `.oso` files.
These scripts are then compiled and used in the Shader Editor
through the :doc:`Script Node </render/shader_nodes/utilities/script>`.

.. tip::

   OSL is especially useful for generating procedural textures, custom BRDFs, or implementing research prototypes.
   It also allows sharing shaders across compatible rendering applications that support the OSL standard.


.. _osl-usage:

Usage
=====

To use Open Shading Language (OSL) in Blender, follow these steps:

#. **Enable OSL Rendering**

   In the :menuselection:`Render Properties` enable
   :ref:`bpy.types.CyclesRenderSettings.shading_system`.

#. **Add a Script Node**

   In the Shader Editor add :doc:`Script Node </render/shader_nodes/utilities/script>` then in the node's properties:

   - Set the *Mode* to *Internal* to use a Blender text data-block, or
   - Set it to *External* to load a shader file from disk (either `.osl` or compiled `.oso`).

   For the internal mode, create a new text data-block in the Text Editor,
   then write or paste your OSL code there.

   Blender will compile the OSL source file automatically.
   If the source is `.osl`, it will be compiled into `.oso` bytecode.
   Compilation errors will be shown in the system console.

#. **Use Shader Outputs**

   Once compiled, the node's outputs will reflect the ``output`` parameters defined in the OSL code.
   These outputs can be connected to any part of the material node tree.


Writing Shaders
===============

For more details on how to write shaders, see the
`OSL Documentation <https://open-shading-language.readthedocs.io/en/latest/>`__.

Here is a simple example:

.. code-block:: cpp

   shader simple_material(
       color Diffuse_Color = color(0.6, 0.8, 0.6),
       float Noise_Factor = 0.5,
       output closure color BSDF = diffuse(N))
   {
       color material_color = Diffuse_Color * mix(1.0, noise(P * 10.0), Noise_Factor);
       BSDF = material_color * diffuse(N);
   }


Closures
========

OSL is different from, for example, RSL or GLSL, in that it does not have a light loop.
There is no access to lights in the scene,
and the material must be built from closures that are implemented in the renderer itself.
This is more limited, but also makes it possible for the renderer to do optimizations and
ensure all shaders can be importance sampled.

The available closures in Cycles correspond to the shader nodes and their sockets;
for more details on what they do and the meaning of the parameters,
see the :doc:`shader nodes manual </render/shader_nodes/shader/index>`.

.. seealso::

   Documentation on OSL's `built-in closures
   <https://open-shading-language.readthedocs.io/en/latest/stdlib.html#material-closures>`__.


BSDF
----

.. function:: diffuse(normal N)
.. function:: oren_nayar(normal N, float roughness)
.. function:: diffuse_ramp(normal N, color colors[8])
.. function:: phong_ramp(normal N, float exponent, color colors[8])
.. function:: diffuse_toon(normal N, float size, float smooth)
.. function:: glossy_toon(normal N, float size, float smooth)
.. function:: translucent(normal N)
.. function:: reflection(normal N)
.. function:: refraction(normal N, float ior)
.. function:: transparent()
.. function:: ashikhmin_velvet(normal N, float sigma)
.. function:: microfacet_multi_ggx_aniso(normal N, vector T, float ax, float ay, color C)
.. function:: microfacet_multi_ggx_glass(normal N, float alpha, float eta, color C)
.. function:: microfacet_f82_tint(distribution, N, T, alpha_x, alpha_y, f0, f82)

   Artistic-friendly conductor BSDF with normal and edge tint, to simulate materials with complex IOR. Based on the `Adobe F82-Tint model <https://helpx.adobe.com/content/dam/substance-3d/general-knowledge/asm/Adobe%20Standard%20Material%20-%20Technical%20Documentation%20-%20May2023.pdf>`__.

   :type distribution: string
   :arg distribution: Light scattering distribution on the rough surface.

      - ``ggx`` or ``multi_ggx``:
        GGX microfacet distribution, takes multiple scattering events between microfacets into account, gives energy conserving results.
      - ``single_ggx``:
        GGX microfacet distribution without energy conservation, can look excessively dark at higher roughness.
      - ``beckmann``:
        Beckmann microfacet distribution.
   :type N: vector
   :arg N: Normal vector at the shading point.
   :type T: vector
   :arg T: Tangent vector at the shading point.
   :type alpha_x: float
   :arg alpha_x: Surface roughness in the U direction with a perceptually linear response over its range.
   :type alpha_y: float
   :arg alpha_y: Surface roughness in the V direction with a perceptually linear response over its range.
   :type f0: color
   :arg f0: Color of the material when viewed straight on.
   :type f82: color
   :arg f82: Edge tint, color of the material when viewed at a 82° angle.


Hair
----

.. function:: hair_reflection(normal N, float roughness_u, float roughness_v, vector T, float offset)
.. function:: hair_transmission(normal N, float roughness_u, float roughness_v, vector T, float offset)
.. function:: hair_chiang(normal N, color sigma, float roughness_u, float roughness_v, float coat, float alpha, float eta)
.. function:: hair_huang(normal N, color sigma, float roughness, float tilt, float eta, float aspect_ratio, float r_lobe, float tt_lobe, float trt_lobe)


BSSRDF
------

.. function:: bssrdf(method, N, radius, albedo)

   Used to simulate subsurface scattering.

   :type method: string
   :arg method:
      Rendering method to simulate subsurface scattering.

      - ``burley``:
        An approximation to physically-based volume scattering.
        This method is less accurate than ``random_walk`` however,
        in some situations this method will resolve noise faster.
      - ``random_walk_skin``:
        Provides accurate results for thin and curved objects.
        Random Walk uses true volumetric scattering inside the mesh,
        which means that it works best for closed meshes.
        Overlapping faces and holes in the mesh can cause problems.
      - ``random_walk``:
        Behaves similarly to ``random_walk_skin`` but modulates
        the *Radius* based on the *Color*, *Anisotropy*, and *IOR*.
        This method thereby attempts to retain greater surface detail and color
        than ``random_walk_skin``.
   :type N: vector
   :arg N: Normal vector of the surface point being shaded.
   :type radius: vector
   :arg radius:
      Average distance that light scatters below the surface.
      Higher radius gives a softer appearance, as light bleeds into shadows and through the object.
      The scattering distance is specified separately for the RGB channels,
      to render materials such as skin where red light scatters deeper.
      The X, Y and Z values are mapped to the R, G and B values, respectively.
   :type albedo: color
   :arg albedo:
      Color of the surface, or physically speaking, the probability that light is reflected for each wavelength.


Volume
------

.. function:: henyey_greenstein(float g)
.. function:: fournier_forand(float B, float IOR)
.. function:: draine(float g, float alpha)
.. function:: rayleigh()
.. function:: absorption()


Other
-----

.. function:: emission()
.. function:: ray_portal_bsdf(vector position, vector direction)
.. function:: holdout()
.. function:: background()


Attributes
==========

Geometry attributes can be read through the ``getattribute()`` function.
This includes UV maps, color attributes and any attributes output from geometry nodes.

The following built-in attributes are available through ``getattribute()`` as well.

``geom:generated``
   Automatically generated texture coordinates, from non-deformed mesh.
``geom:uv``
   Default render UV map.
``geom:tangent``
   Default tangent vector along surface, in object space.
``geom:undisplaced``
   Position before displacement, in object space.
``geom:dupli_generated``
   For instances, generated coordinate from instancer object.
``geom:dupli_uv``
   For instances, UV coordinate from instancer object.
``geom:trianglevertices``
   Three vertex coordinates of the triangle.
``geom:numpolyvertices``
   Number of vertices in the polygon (always returns three currently).
``geom:polyvertices``
   Vertex coordinates array of the polygon (always three vertices currently).
``geom:name``
   Name of the object.
``geom:is_smooth``
   Is mesh face smooth or flat shaded.
``geom:is_curve``
   Is object a curve or not.
``geom:curve_intercept``
   0..1 coordinate for point along the curve, from root to tip.
``geom:curve_thickness``
   Thickness of the curve in object space.
``geom:curve_length``
   Length of the curve in object space.
``geom:curve_tangent_normal``
   Tangent Normal of the strand.
``geom:is_point``
   Is point in a point cloud or not.
``geom:point_radius``
   Radius of point in point cloud.
``geom:point_position``
   Center position of point in point cloud.
``geom:point_random``
   Random number, different for every point in point cloud.
``path:ray_length``
   Ray distance since last hit.
``object:random``
   Random number, different for every object instance.
``object:index``
   Object unique instance index.
``object:location``
   Object location.
``material:index``
   Material unique index number.
``particle:index``
   Particle unique instance number.
``particle:age``
   Particle age in frames.
``particle:lifetime``
   Total lifespan of particle in frames.
``particle:location``
   Location of the particle.
``particle:size``
   Size of the particle.
``particle:velocity``
   Velocity of the particle.
``particle:angular_velocity``
   Angular velocity of the particle.


.. _render-shader-nodes-osl-trace:

Trace
=====

:guilabel:`CPU Only`

We support the ``trace(point pos, vector dir, ...)`` function,
to trace rays from the OSL shader. The "shade" parameter is not supported currently,
but attributes can be retrieved from the object that was hit using the
``getmessage("trace", ..)`` function. See the OSL specification for details on how to use this.

This function cannot be used instead of lighting;
the main purpose is to allow shaders to "probe" nearby geometry,
for example to apply a projected texture that can be blocked by geometry,
apply more "wear" to exposed geometry, or make other ambient occlusion-like effects.


Metadata
========

Metadata on parameters controls how they are displayed in the user interface.
The following metadata entries are supported:

``[[ string label = "My Label" ]]``
   Custom display name of the parameter in the user interface.

``[[ string widget = "null" ]]``
   Hides the parameter from the user interface.

``[[ string widget = "boolean" ]]`` or ``[[ string widget = "checkBox" ]]``
   Displays an integer parameter as a boolean checkbox.


Limitations
===========

.. important::

   OSL is not supported with GPU rendering unless using the OptiX backend.

Some OSL features are not available when using the OptiX backend. Examples include:

- Texture lookups require OSL to be able to determine a constant image file path for each
   texture call.
- Some noise functions are not available. Examples include *Cell*, *Simplex*, and *Gabor*.
- The :ref:`trace <render-shader-nodes-osl-trace>` function is not functional.
  As a result of this, the :ref:`Ambient Occlusion <bpy.types.ShaderNodeAmbientOcclusion>`
  and :ref:`Bevel <bpy.types.ShaderNodeBevel>` nodes do not work.

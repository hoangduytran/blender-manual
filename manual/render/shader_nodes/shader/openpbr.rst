.. _bpy.types.ShaderNodeBsdfOpenPBR:

***************
OpenPBR BSDF
***************

.. figure:: /images/shader_nodes/ShaderNodeBsdfOpenPBR.webp
   :align: right
   :alt: OpenPBR Surface BSDF

The *OpenPBR* surface shading model is an über-shader for modeling various CG materials used in practice.
The model is intended as a standard for computer graphics, to enable interchangeability across various
:abbr:`DCC (Digital Content Creation)` softwares.

The current implementation in Blender is based on
`OpenPBR Surface Specification <https://academysoftwarefoundation.github.io/OpenPBR>`__ v1.1.2.

Layers
======

OpenPBR is a layered model that has a mixture of metallic and dielectric BSDFs as the
:ref:`bpy.types.ShaderNodeOpenPBR.Base`, topped by optional thin-film, coat, and fuzz layers.

Metals are fully opaque and have characteristic specularity that differ from dielectrics.

The dielectric part represents three components that can be mixed:

- :ref:`Translucent <bpy.types.ShaderNodeOpenPBR.Transmission>`: dielectric with translucent internal media.
- Diffuse: dielectric with opaque internal media.
- :ref:`bpy.types.ShaderNodeOpenPBR.Subsurface`: dielectric with dense highly scattering internal media.

All three dielectric components share the same specular boundary.

An optional :ref:`Thin Film <bpy.types.ShaderNodeOpenPBR.ThinFilm>` layer sits on top of metal and dielectric, to create iridescent effect.

On top comes an optional glossy :ref:`bpy.types.ShaderNodeOpenPBR.Coat`, which may have an absorbing medium.

And finally an optional :ref:`bpy.types.ShaderNodeOpenPBR.Fuzz` layer sits on top of everything else, to representing the reflection from micro-fibers.

Light :ref:`bpy.types.ShaderNodeOpenPBR.Emission` can also be added, which emits from below the coat and fuzz layers.

.. figure:: /images/shader_nodes/openpbr_layers.svg

   Schematic illustration of the OpenPBR model. Horizontal stacking represents mixture, vertical stacking represents layering.


Thin Wall Mode
--------------

When the :ref:`bpy.types.ShaderNodeOpenPBR.thinWall` Boolean is enabled,
the surface is switched to thin-walled mode.

In this mode, the surface is a zero-thickness slab that looks the same from front and back, as shown
in the schematic illustration above.

.. note::
   - The :ref:`Subsurface Radius <bpy.types.ShaderNodeOpenPBR.Subsurface.Radius>` and
     :ref:`Subsurface Radius Scale <bpy.types.ShaderNodeOpenPBR.Subsurface.RadiusScale>`
     inputs are irrelevant in thin-walled mode.
   - When using thin-walled mode in EEVEE, the :ref:`eevee-materials-thickness`
     should be set to 0, and the :ref:`Thickness Mode <bpy.types.Material.thickness_mode>` should be set to Slab.

Inputs
======

.. _bpy.types.ShaderNodeOpenPBR.Base:

Base
----
The bulk material structure, consisting of a mix of metal and dielectric components.

Weight
   Scalar multiplier of the :ref:`Base Color <bpy.types.ShaderNodeOpenPBR.Base.Color>`.

   .. figure:: /images/shader_nodes/openpbr-base-weight.webp
      :align: center

      Base Weight from 0.0 to 1.0

.. _bpy.types.ShaderNodeOpenPBR.Base.Color:

Color
   Color of the diffuse component, and the metallic reflection at normal incidence.

   .. figure:: /images/shader_nodes/openpbr-base-color.webp
      :align: center

      Various Base Color on diffuse materials

   .. figure:: /images/shader_nodes/openpbr-base-color-metal.webp
      :align: center

      Various Base Color on metallic materials

Metalness
   Blend factor between dielectric and metallic components.
   At 0 the material is fully dielectric, at 1 it is fully metallic.
   A physical value should be either 0 or 1.

   .. figure:: /images/shader_nodes/openpbr-base-metalness.webp
      :align: center

      Metalness from 0.0 to 1.0

Diffuse Roughness
   Roughness of the diffuse component, based on the `Oren-Nayar model <https://arxiv.org/pdf/2410.18026>`__.
   0.0 is perfect Lambertian reflection, such as moon and unfinished wood;
   higher values are for rougher materials, such as clay, plaster and sand.

   .. figure:: /images/shader_nodes/openpbr-base-diffuse-roughness.webp
      :align: center

      Diffuse Roughness from 0.0 to 1.0


Specular
--------
Controls the primary specular reflection of the base dielectric.

Weight
   Modulates the dielectric reflectivity at normal incidence, and the metallic
   reflection. When it is 0.0, the specular reflection disappears entirely; when above
   1.0, the reflectivity is increased above the level specified by
   :ref:`bpy.types.ShaderNodeOpenPBR.Specular.IOR`. Keep the value 1.0
   for physically correctness, and adjust :ref:`bpy.types.ShaderNodeOpenPBR.Specular.IOR`
   instead for specularity.

   .. note::
      In OpenPBR v1.1, specular weight modifies the IOR, therefore also changes the refraction direction.

   .. figure:: /images/shader_nodes/openpbr-specular-weight.webp
      :align: center

      Specular Weight from 0.0 to 1.0

Color
   Tints the metallic reflection at near-grazing incidence, and the whole dielectric
   reflection.

   .. figure:: /images/shader_nodes/openpbr-specular-color.webp
      :align: center

      Specular Color from white to red on dielectrics

   .. figure:: /images/shader_nodes/openpbr-specular-color-metal.webp
      :align: center

      Specular Color from white to red on metals

Roughness
   Specifies microfacet roughness for both dielectric and metallic components. 0.0 is
   perfect mirror reflection, 1.0 is completely rough.

   .. figure:: /images/shader_nodes/openpbr-specular-roughness.webp
      :align: center

      Specular Roughness from 0.0 to 1.0

Roughness Anisotropy :guilabel:`Cycles Only`
   Amount of anisotropy for glossy, transmission and metallic components.
   Higher values give elongated highlights along the
   :ref:`Tangent <bpy.types.ShaderNodeOpenPBR.Geometry.Tangent>` direction.

   .. figure:: /images/shader_nodes/openpbr-specular-roughness-anisotropy.webp
      :align: center

      Specular Roughness Anisotropy from 0.0 to 1.0

.. _bpy.types.ShaderNodeOpenPBR.Specular.IOR:

IOR
   Controls the refractive index of the dielectric. For most materials, the IOR is
   between 1.0 (vacuum and air) and 4.0 (germanium). The default value of 1.5 is a good
   approximation for glass.

   .. figure:: /images/shader_nodes/openpbr-specular-ior.webp
      :align: center

      Specular IOR from 1.0 to 2.4 on transmissive materials

.. _bpy.types.ShaderNodeOpenPBR.Transmission:

Transmission
------------
For modeling materials that transmit and refract light into the object interior, ranging
from clear or colored glass and liquids to translucent materials with significant
scattering such as fruit juice, murky water, and opalescent glass.

Weight
   Blends between transmission and other opaque dielectric components. A physical value should be either 0 or 1.

   .. figure:: /images/shader_nodes/openpbr-transmission-weight.webp
      :align: center

      Transmission Weight from 0.0 to 1.0

.. _bpy.types.ShaderNodeOpenPBR.Transmission.Color:

Color
   Tint the dielectric refraction.

   .. figure:: /images/shader_nodes/openpbr-transmission-color.webp
      :align: center

      Various Transmission Color

Depth :guilabel:`Cycles Only`
   Controls the depth into the internal medium at which the :ref:`Transmission Color <bpy.types.ShaderNodeOpenPBR.Transmission.Color>`
   is realized; if set to 0, internal medium is absent, and :ref:`Transmission Color <bpy.types.ShaderNodeOpenPBR.Transmission.Color>`
   acts as a constant (on-surface) transmission tint.

   .. figure:: /images/shader_nodes/openpbr-transmission-depth.webp
      :align: center

      Transmission Depth from 0 to 10cm

.. _bpy.types.ShaderNodeOpenPBR.Transmission.Scatter:

Scatter :guilabel:`Cycles Only`
   Scattering coefficients of the internal medium per color channel.

   .. note::
      For Transmission Scatter to take effect, :ref:`Volume Bounces <bpy.types.CyclesRenderSettings.volume_bounces>`
      needs to be none-zero.

   .. figure:: /images/shader_nodes/openpbr-transmission-scatter.webp
      :align: center

      Scatter varying from green to red to purple, with a yellow
      :ref:`Transmission Color <bpy.types.ShaderNodeOpenPBR.Transmission.Color>`

Scatter Anisotropy :guilabel:`Cycles Only`
   Directionality of the scattering of the internal medium. 0 is isotropic, negative
   is backward, positive is forward.

   .. figure:: /images/shader_nodes/openpbr-transmission-scatter-anisotropy.webp
      :align: center

      Transmission Scatter Anisotropy from -1.0 to 1.0, with a blue :ref:`Transmission Color <bpy.types.ShaderNodeOpenPBR.Transmission.Color>`
      and a green :ref:`Transmission Scatter <bpy.types.ShaderNodeOpenPBR.Transmission.Scatter>`

Dispersion Scale :guilabel:`Cycles Only`
   Scales the amount of dispersion, causing the light to be split in rainbow colors.

   .. figure:: /images/shader_nodes/openpbr-transmission-dispersion.webp
      :align: center

      IOR = 2.4, Dispersion Abbe Number = 20, Dispersion Scale from 0.0 to 1.0

Dispersion Abbe Number :guilabel:`Cycles Only`
   `Abbe number <https://web.archive.org/web/20260825151347/https://www.rp-photonics.com/abbe_number.html>`__
   of the base dielectric medium.
   The amount of dispersion is roughly proportional to
   :math:`\frac{\mathrm{Dispersion\ Scale}}{\mathrm{Dispersion\ Abbe\ Number}}`,
   so lower Abbe number (together with higher refractive index) gives stronger dispersion.

.. note::
   Dispersion works via randomly sampling from visible wavelengths. To reduce the color noise,
   higher amount of :ref:`Samples <bpy.types.CyclesRenderSettings.samples>`
   and higher value of :ref:`Indirect Light Clamping <bpy.types.CyclesRenderSettings.sample_clamp_indirect>`
   are needed.

.. _bpy.types.ShaderNodeOpenPBR.Subsurface:

Subsurface
----------
Generates a soft appearance due to light scattering under the surface. Used to render
materials such as skin, milk and wax.

Weight
   Blends between diffuse-glossy and subsurface components.

   .. figure:: /images/shader_nodes/openpbr-subsurface-weight.webp
      :align: center

      Subsurface Weight from 0.0 to 1.0

Color
   Observed reflection albedo color of the subsurface.

   .. figure:: /images/shader_nodes/openpbr-subsurface-color.webp
      :align: center

      Various Subsurface Color

.. _bpy.types.ShaderNodeOpenPBR.Subsurface.Radius:

Radius
   The average distance that a ray travels through the medium before being absorbed or
   scattered. Together with :ref:`Subsurface Radius Scale <bpy.types.ShaderNodeOpenPBR.Subsurface.RadiusScale>`,
   this controls the apparent density of the medium.

   .. figure:: /images/shader_nodes/openpbr-subsurface-radius.webp
      :align: center

      Subsurface Radius from 0.1cm to 5cm

.. _bpy.types.ShaderNodeOpenPBR.Subsurface.RadiusScale:

Radius Scale
   Multiplier to :ref:`Subsurface Radius <bpy.types.ShaderNodeOpenPBR.Subsurface.Radius>`
   per color channel. The default value approximates Rayleigh scattering.

   .. figure:: /images/shader_nodes/openpbr-subsurface-radius-scale.webp
      :align: center

      Various Subsurface Radius Scale

Scatter Anisotropy :guilabel:`Cycles Only`
   Directionality of scattering within the subsurface medium.
   Zero scatters uniformly in all directions, positive values scatter more in the forward
   direction, and negative values scatter more backwards.
   For example, skin has been measured to have an anisotropy of 0.8.

   .. figure:: /images/shader_nodes/openpbr-subsurface-scatter-anisotropy.webp
      :align: center

      Subsurface Scatter Anisotropy from -0.9 to 0.9

.. _bpy.types.ShaderNodeOpenPBR.Coat:

Coat
----
A layer of coat on top of the material that transmits and possibly absorbs light, to
simulate the appearance of objects with colored varnish or lacquer.

Weight
   Coverage weight of the coat layer.

   .. figure:: /images/shader_nodes/openpbr-coat-weight.webp
      :align: center

      Coat Weight from 0.0 to 1.0

Color
   Observed tint color of the underlying base at normal incidence due to absorption in
   the coat.

   .. figure:: /images/shader_nodes/openpbr-coat-color.webp
      :align: center

      Various Coat Color

Roughness
   Roughness of the coat layer.

   .. figure:: /images/shader_nodes/openpbr-coat-roughness.webp
      :align: center

      Coat Roughness from 0.0 to 1.0

Roughness Anisotropy :guilabel:`Cycles Only`
   Anisotropy of the coat layer. Higher values give elongated highlights along the
   :ref:`Coat Tangent <bpy.types.ShaderNodeOpenPBR.Geometry.CoatTangent>`.

   .. figure:: /images/shader_nodes/openpbr-coat-roughness-anisotropy.webp
      :align: center

      Coat Roughness Anisotropy from 0.0 to 1.0

IOR
   Refractive index of the coat layer.

   .. figure:: /images/shader_nodes/openpbr-coat-ior.webp
      :align: center

      Coat IOR from 1.2 to 2.4

Darkening
   Default to 1 for physically correct darkening effect due to internal reflections in
   the coat. When set to 0, the base albedo is boosted so that the observed coated color
   matches the specified base layer color.

   .. figure:: /images/shader_nodes/openpbr-coat-darkening.webp
      :align: center

      Coat Darkening from 0.0 to 1.0, with a yellow base layer

.. _bpy.types.ShaderNodeOpenPBR.Fuzz:

Fuzz
----
The topmost scattering layer simulating fuzzy or dusty appearance. Used for modeling fabrics with velvet-like
reflection near edges, or dust on materials.

Weight
   Coverage weight of the fuzz layer.

   .. figure:: /images/shader_nodes/openpbr-fuzz-weight.webp
      :align: center

      Fuzz Weight from 0.0 to 1.0

Color
   Color of the fuzz reflection.

   .. figure:: /images/shader_nodes/openpbr-fuzz-color.webp
      :align: center

      Various Fuzz Color

Roughness
   Controls how fiber-like the fuzz layer is. At low roughness the fuzz produces a
   high-sheen fabric appearance, while at high roughness it produces a dusty appearance.

   .. figure:: /images/shader_nodes/openpbr-fuzz-roughness.webp
      :align: center

      Fuzz Roughness from 0.0 to 1.0

.. _bpy.types.ShaderNodeOpenPBR.Emission:

Emission
--------
Light emission from the base layer.

Luminance
   Emission luminance.

   .. figure:: /images/shader_nodes/openpbr-emission-luminance.webp
      :align: center

      Emission Luminance from 0 to 5, with a coat layer on top

Color
   Color of the light emission.

   .. figure:: /images/shader_nodes/openpbr-emission-color.webp
      :align: center

      Various Emission Colors

.. _bpy.types.ShaderNodeOpenPBR.ThinFilm:

Thin Film :guilabel:`Cycles Only`
---------------------------------
Simulates the effect of rainbow-like color fringes due to interference of a thin film
sitting on top of the material.

Weight
   Coverage weight of the thin film.

   .. figure:: /images/shader_nodes/openpbr-thinfilm-weight.webp
      :align: center

      Thin Film Weight from 0.0 to 1.0

Thickness
   Thickness of the thin film in micrometers.

   .. figure:: /images/shader_nodes/openpbr-thinfilm-thickness.webp
      :align: center

      Thin Film Thickness from 0.1 to 1.2 micrometers, with base IOR = 1.0 and film IOR = 1.33

IOR
   Refractive index of the thin film.

   .. figure:: /images/shader_nodes/openpbr-thinfilm-ior.webp
      :align: center

      Thin Film IOR from 1.0 to 2.0, with base IOR = 1.5


Geometry
--------
Geometry-related properties.

Opacity
   Controls the transparency of the material, at 0.0 it is fully transparent, and at 1.0
   fully opaque.

   .. figure:: /images/shader_nodes/openpbr-geometry-opacity.webp
      :align: center

      Opacity from 0.0 to 1.0

.. _bpy.types.ShaderNodeOpenPBR.thinWall:

Thin Walled
   When enabled, the geometry becomes a thin structure with the same material on both
   sides. Useful for modeling thin objects such as window, papers and leaves.

   .. list-table::
      :widths: auto
      :align: center

      * - .. figure:: /images/render_shader-nodes_shader_principled_thin_subsurface.webp
             :width: 768px

             Subsurface Weight = 1, Anisotropy from -0.7 to 0.7

        - .. figure:: /images/shader_nodes/openpbr-transmission-thin-walled.webp
             :width: 512px

             Transmission = 1, Thin Wall off and on

Normal
   Shading normal of the base layer.

.. _bpy.types.ShaderNodeOpenPBR.Geometry.Tangent:

Tangent :guilabel:`Cycles Only`
   Tangent direction of the anisotropy on the base layer.

Coat Normal
   Shading normal of the coat layer.

.. _bpy.types.ShaderNodeOpenPBR.Geometry.CoatTangent:

Coat Tangent :guilabel:`Cycles Only`
   Tangent direction of the anisotropy on the coat layer.

Outputs
=======

BSDF
   Standard shader output.

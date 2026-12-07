.. _bpy.types.ShaderNodeAddShader:

**********
Add Shader
**********

.. figure:: /images/node-types_ShaderNodeAddShader.webp
   :align: right
   :alt: Add Shader node.

The *Add Shader* node combines two shaders additively.

Unlike the :doc:`Mix Shader <mix>`, which blends between two shaders using a *Factor*, the *Add Shader* node
adds both shaders together without weighting or reduction.

For adding RGB color values rather than shaders, use the :doc:`Mix Node </render/shader_nodes/color/mix>`
set to *Add* instead.


Inputs
======

Shader
   Standard shader input. The node provides two *Shader* inputs to be added together.


Properties
==========

This node has no properties.


Outputs
=======

Shader
   Standard shader output containing the added shaders.


Add vs. Mix Shader (Energy Conservation)
========================================

In physically based rendering, materials should be energy conserving, meaning a surface cannot reflect more
light than it receives. The *Add Shader* node does not inherently violate this principle; for example, adding an
emissive component to a reflective surface, or combining volume scattering with absorption, is physically valid.

However, when two reflective surface :abbr:`BSDF (Bidirectional Scattering Distribution Function)s` are added
together (such as a :doc:`Diffuse BSDF <diffuse>` and a :doc:`Glossy BSDF <glossy>`), their reflection values are
summed directly. If their combined reflected energy exceeds the incident energy, the resulting material is no longer
energy conserving and may behave unpredictably under various lighting conditions (for example, appearing unnaturally
bright under strong illumination).

By comparison, the :doc:`Mix Shader <mix>` interpolates between its two inputs for *Factor* values from 0.0 to 1.0.
While this keeps the combined reflection within the range of the inputs, it does not automatically guarantee
physical plausibility; appropriate factor sources (such as a :doc:`Fresnel </render/shader_nodes/input/fresnel>` or
:doc:`Layer Weight </render/shader_nodes/input/layer_weight>` node) and realistic input values are still required.

For common layered surface materials, using a single :doc:`Principled BSDF <principled>` is often preferable, as it
coordinates multiple components (such as base diffuse, specular reflections, and clearcoat) within a single node.


Recommended Use Cases
=====================

The *Add Shader* node is intended for specific additive workflows:

Adding Emission to a Surface
   Adding an :doc:`Emission <emission>` shader to a surface BSDF (such as a :doc:`Principled BSDF <principled>`).
   The surface BSDF handles the reflection of surrounding lights, while the Emission shader adds self-illumination
   independently (e.g. glowing patterns, illuminated instrument panels, or bioluminescence).

Volume Shading
   In custom volume setups, combining separate volume components, such as adding a
   :doc:`Volume Scatter <volume_scatter>` shader and a :doc:`Volume Absorption <volume_absorption>` shader,
   or adding an :doc:`Emission <emission>` shader to a volume for fire or glowing gas.

Stylized Effects
   Creating non-photorealistic materials where physical light transport is intentionally disregarded, such as
   holograms, ghostly apparitions, or additive glow effects.


Examples
========

Surface with Glowing Pattern
----------------------------

To create a surface that reflects scene lighting while also emitting its own light:

1. Connect a :doc:`Principled BSDF <principled>` to the first *Shader* input of the *Add Shader* node to define
   the base material (e.g. painted metal).
2. Connect an :doc:`Emission <emission>` shader to the second *Shader* input of the *Add Shader* node.
3. Use a texture mask connected to the *Color* or *Strength* input of the Emission shader to control which parts
   of the surface emit light.

.. note::

   Do not use the *Add Shader* node to place a glossy reflection coat on top of a diffuse material.
   Use the :doc:`Principled BSDF <principled>` with its *Coat* settings, or mix the shaders with a
   :doc:`Mix Shader <mix>` and a :doc:`Fresnel </render/shader_nodes/input/fresnel>` node.

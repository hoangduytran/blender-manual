.. index:: Compositor Nodes; Scale
.. _bpy.types.CompositorNodeScale:

**********
Scale Node
**********

.. figure:: /images/node-types_CompositorNodeScale.webp
   :align: right
   :alt: Scale Node.

This node scales an image by a factor.


Inputs
======

Image
   Standard image input.
Type
   The type of scaling operation, which determines the scaling factor.

   :Relative:
      Specifies the scale factor directly.
   :Absolute:
      Compute the scale factor such that the image matches the given dimensions.
      Note that counterintuitively, the final dimensions of the image after later realization might
      not match the given dimensions due to float precision errors when applying the scale factor,
      as well as the fact that transformations are centered, meaning the image can't simply increase by just one pixel,
      because another pixel will have to grow in the opposite direction.
   :Scene Size:
      Uses the scene resolution scale as the scale factor.
   :Render Size:
      Computes the scale factor such that the image matches the dimensions of the render resolution.
      Note that this has the same limitations as the Absolute type.
Frame Type :guilabel:`Render Size`
   How the image fits in the camera frame.

   :Stretch: Stretches the image so that it fits into the render size.
   :Fit: Scales the image until the bigger axis "fits" into the render size.
   :Crop: Cuts the image so that it is the same aspect ratio as the render size.
X, Y
   Scale in the axis directions, only available if *Space* is set to *Relative* or *Absolute*.


Sampling
--------

Interpolation
   Determines how pixel values are interpolated when scaling or transforming images.

   :Nearest:
      Uses the value of the closest pixel with no smoothing.
      This is the fastest method and is well-suited for pixel art or low-resolution images
      where sharp, blocky edges are desirable.
      In animations, motion appears in single-pixel steps, which can cause visible jittering.
   :Bilinear:
      Averages the values of surrounding pixels to create a smoother result than *Nearest*.
      Provides a good balance between performance and visual quality.
   :Bicubic:
      Computes a weighted average of a larger neighborhood of pixels for even smoother results.
      Ideal for photographic images or gradients where preserving fine detail is important.
   :Anisotropic:
      Adjusts interpolation based on the direction and scale of the transformation.
      Helps reduce blurring or aliasing when scaling at steep angles or uneven resolutions,
      especially useful in textures viewed at oblique angles or in detailed 3D projections.

Extension X/Y
   The extension mode applied to the X axis.

   :Clip: Areas outside of the image are filled with transparency.
   :Extend: Areas outside of the image are filled with the closest boundary pixel in the image.
   :Repeat: Areas outside of the image are filled with repetitions of the image.


Outputs
=======

Image
   Standard image output.


Usage
=====

Interactive Gizmo
-----------------

The Scale node provides an interactive gizmo for adjusting the size
of an image directly in the preview.

Dragging the gizmo adjusts the scale inputs, allowing the image
to be resized interactively.

The gizmo supports multiple transformations connected in sequence,
allowing adjustments to account for preceding transformations.

See :ref:`Node Gizmos <compositor-node-gizmos>` for information on
enabling and using gizmos in the Compositor and Image Editor.


Examples
========

For instance X: 0.5 and Y: 0.5 would produce an image which width and
height would be half of what they used to be.

Use this node to match image sizes.
Most nodes produce an image that is the same size as the image input into their top image socket.
To uniformly combine two images of different size,
the second image has to be scaled up to match the resolution of the first.

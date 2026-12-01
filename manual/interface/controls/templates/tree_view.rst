.. _ui-tree-view:

*********
Tree View
*********

.. figure:: /images/interface_controls_templates_tree_view.png
   :align: right
   :figwidth: 268px

   Example of a Tree View with expanded items.

The Tree View is used to display hierarchical data in a structured,
expandable layout. Unlike the :ref:`ui-list-view`,
items can contain child items that can be expanded or collapsed.

This control is commonly used to organize nested elements such as
node trees, collections, or grouped settings.


Expand / Collapse
=================

Items that contain children display a disclosure triangle.
Click :kbd:`LMB` on the triangle to expand or collapse the item.

Expanded items show their child entries indented beneath them.
Collapsed items hide their contents.


Navigation
==========

Tree Views can be navigated using the keyboard and mouse.

Mouse Wheel
   Scrolls through the Tree View vertically.

Page Up :kbd:`PageUp`
   Scrolls up by one page.

Page Down :kbd:`PageDown`
   Scrolls down by one page.

Home :kbd:`Home`
   Scrolls to the beginning of the Tree View.

End :kbd:`End`
   Scrolls to the end of the Tree View.


Select
======

Click :kbd:`LMB` on an item to select it.

Selection behavior may vary depending on the context.
Some Tree Views allow multi-selection.


Rename
======

If supported, items can be renamed by double-clicking them
or by pressing :kbd:`F2`.


Hierarchy
=========

Child items are visually indented to reflect their relationship
to parent items.

Depending on the context, items may support:

- Drag-and-drop reordering.
- Moving items between parent entries.
- Reorganizing nested structures.


Context Menu
============

Right-click (:kbd:`RMB`) on an item to open a context menu
with operators specific to that entry.


Filtering and Sorting
=====================

Tree Views support filtering and sorting options to help organize and locate items in large hierarchies.

Search
   Filters item names that match the search string.

   :bl-icon:`arrow_leftright`
      Inverts the search results to show items that do not match the search string.

:bl-icon:`sortalpha`
   Sorts items alphabetically.

:bl-icon:`sort_desc`
   Reverses the current sorting order.


Modification Buttons
====================

Depending on the context, buttons may appear alongside the Tree View
to add, remove, or reorder items.

These behave similarly to the modification buttons in the
:ref:`ui-list-view`.

.. highlight:: sh

***********************
Installation on Windows
***********************

This guide covers the following topics:

#. `Installing Python`_ (used to "convert" the source files to HTML)
#. `Installing Git and Downloading the Repository`_
#. `Setting up the Build Environment`_


Installing Python
=================

#. Download the `Python installation package <https://www.python.org/downloads/>`__ for Windows. In this guide version
   3.9.x is used.
#. Install Python with the installation wizard. Please make sure that you enable the "Add Python to PATH" option:

   .. figure:: /images/about_contribute_install_windows_installer.png

      The option must be enabled so you can build the manual with the make script.

   All other settings can remain as set by default.


Installing Git and Downloading the Repository
=============================================

In this guide, we will use the official Git client, though any Git client will do.

#. Download and install `Git <https://git-scm.com/download/win>`__ for Windows.
#. Simply check out the Blender Manual's repository using::

      cd ~
      git lfs install
      git clone https://projects.blender.org/blender/blender-manual.git

#. The repository will now be downloaded which may take a few minutes depending on your internet connection.

.. note::

   This process can be completed using a graphical Git client, in that case you will just use the repository address
   in the URL field provided by your client::

      https://projects.blender.org/blender/blender-manual.git


Setting up the Build Environment
================================

- Open a Terminal window.
- Enter the ``blender-manual`` folder which was just added by ``git clone``::

     cd C:\blender-manual

- Install dependencies::

     make setup

.. note::

   Run ``make setup`` again when Python dependencies change.

.. tip::

   ``make setup`` creates a virtual environment and installs the dependencies::

      python -m venv .venv
      .venv\Scripts\python -m pip install --upgrade pip
      .venv\Scripts\python -m pip install --upgrade -r requirements.txt

   This avoids interfering with the system Python installation, following `PEP 668 <https://peps.python.org/pep-0668/>`__

   The Sphinx command is available at::

      .venv/Scripts/sphinx-build

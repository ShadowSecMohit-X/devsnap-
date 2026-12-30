devsnap

when i switch between coding projects, my folders, terminals, notes, and links end up all over the place. coming back later, i usually forget what i had open. devsnap saves a snapshot of that workspace and tries to bring it back when i need it.

setup and install
clone the repo first:
git clone https://github.com/ShadowSecMohit-X/devsnap.git
cd devsnap

if there is a requirements.txt file, check what packages it needs (on my mac i use python3 and pip3). if a module is missing, just install it with pip.

how i use it
these commands match my local setup — just double check the main python file name in the repo before running:

- save a snapshot:
  python3 main.py save work
  (replace "work" with any name you want for that snapshot)

- list saved snapshots:
  python3 main.py list

- restore a snapshot:
  python3 main.py restore work
  (use the same name you saved earlier)

executable / binary
you can also download the build from github releases and run it directly. on macos, gatekeeper or permissions might pop up so you may need to allow it in system settings, and on windows smartscreen or antivirus might warn you.

what works and what doesnt
- works: basic save, list, and restore flow on my local folders
- messy: if i move a folder or change its path, restore can break or miss stuff
- error handling is pretty rough, you just get a traceback
- havent tested every os or edge case

ai usage
used ai for a bit of boilerplate, structure ideas, and debugging, then edited and tested everything myself on my machine.
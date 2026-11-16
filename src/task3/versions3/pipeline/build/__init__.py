"""Point-in-time construction layer L2 (core_structure section 2).

Everything here is a **pure function of the frame it is handed**: no file read,
no file write, no global state. Gates ``T10-G2``/``G3``/``G6`` re-call these
functions with perturbed input and compare bit for bit, which only means
something if the result depends on the argument alone.
"""

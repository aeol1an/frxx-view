## Release Notes

### V1.0 !!!!

- Linked spectra and moment displays with frxx cases
- Improved I/Q QC with json schema
- Actual QC operation is given to frxx
- This package is now pure python!
- Improved spectra plotting navigation!
- Frxxv now needs `:terrain` in order to show AGL beam height, due to opentopo api rate limiting.
- Implemented `:replot` command for explicit replotting, useful to refresh spectra Y axis to AGL. Don't want scrolling to cause infinite HTTP requests!
- `:displaymask` is now persistent for frxx cases. 
- Added per-ray edit history and spectral dealiasing. Use `:bnd` and `:u N` to set folds, and `:sda` to inspect the contours on the original grid. Normal view unfolds the data and fits the shared velocity range automatically.
- Added :sb, :lsb, and :psb to save, list, and restore named spectra views in frxx_saved_spectra.json. :lsb shows AZ for PPI and EL for RHI.

## Release Notes

- Improved I/Q QC with json schema
- Actual QC operation is given to frxx
- This package is now pure python!
- Improved spectra plotting navigation!
- Frxxv now needs `:terrain` in order to show AGL beam height, due to opentopo api rate limiting.
- Implemented `:replot` command for explicit replotting, useful to refresh spectra Y axis to AGL. Don't want scrolling to cause infinite HTTP requests!
- `:displaymask` is now persistent for frxx cases. 

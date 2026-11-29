Fire NOC Management System - macOS Installation (Unsigned Build)
==================================================================

Demo Login Credentials (Local Sample Database)
----------------------------------------------
  Administrator : sample_admin_deshmukh        / firenoc2026
  Fire Officer  : sample_officer_ranjan        / firenoc2026
  Applicant     : sample_meena@example.invalid / firenoc2026 (email login)

1. Drag "Fire NOC Management System.app" into the Applications folder.

2. Because this app is not signed with an Apple Developer ID, macOS Gatekeeper
   will block it on a normal double-click the first time you open it.

   Option A (Recommended):
   - Open Finder -> Applications
   - Right-click (or Control-click) "Fire NOC Management System.app"
   - Click "Open"
   - In the dialog that appears, click "Open" again.

   Option B (Terminal fallback, if macOS still refuses to open it):
   Run this command in Terminal:

       xattr -cr "/Applications/Fire NOC Management System.app"

   Then open the app normally.

Note: This build targets Apple Silicon (arm64) Macs only.

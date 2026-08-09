# Use a GitHub App for repository evidence

Goal 5 uses a GitHub App rather than an OAuth App for repository evidence. Users install it only on repositories they choose, and it requests read-only repository metadata and contents; this preserves the private-code boundary because OAuth cannot restrict source-code access to selected repositories or read-only access.

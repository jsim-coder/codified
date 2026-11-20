# Security policy

## Reporting a vulnerability

Do not report security vulnerabilities through public GitHub issues.

Until a dedicated security contact is established, record suspected vulnerabilities privately and do not include secrets or enquiry contents in repository commits.

## Development requirements

- Do not commit credentials, tokens, private keys, or personal information.
- Use test data only during development. A real enquiry does not belong in this repository.
- The public site stores an enquiry when a visitor submits the form. Do not treat that form as safe until the server validates it. The Lambda in this repository does that validation.
- This release has no public list of enquiries. Do not add one without an authentication check.
- Run the test workflow before deployment.

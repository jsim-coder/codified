# Mystyled

A customer portal for Styled Electrical. Customers book work and follow the job. Staff run the same jobs from an admin view.

A customer signs in to home, book a job, my jobs, documents, rewards, and account. Staff use a separate admin view for clients, bookings, rewards, and settings, and can open a client's own pages. A customer cannot open another customer's records.

A job is labelled from its facts, from requested through to paid or unsuccessful. Staff can link one ServiceM8 company and read that company's jobs and invoices. The read does not change ServiceM8. Accounts, properties, jobs, and rewards are in DynamoDB. The pages stay on CloudFront, and Python checks the role before it reads or writes a record.

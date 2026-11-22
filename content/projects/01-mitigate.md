# Mitigate

An anti-fraud portal for lending teams. Check, confirm, and keep the title secured.

A lender signs in, orders a title search, and can monitor a title in Victoria, New South Wales, or Queensland. A new company starts on a demo ledger, moves through training, and reaches the live site once it is verified. The dashboard shows each folio, its document, who receives an alert, and tags such as covenants, priority, commercial, and residential.

Ordering is one job: select, confirm, then wait while the search and the alert are placed. The pages are static and served over HTTPS. Sign-in is a user pool, the ledger is in DynamoDB in Sydney, and Python places the orders and receives the alert callbacks.

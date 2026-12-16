# Overnight posting order

The overnight batch posts transactions for each business day in sequence. On some days a payment posts before a deposit that arrived the same day, which can make the balance drop below zero for a moment and trigger a Courtesy Pay fee.

The posting reference shows the real order: the date followed by the sequence number within that day.

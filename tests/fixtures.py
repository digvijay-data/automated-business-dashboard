"""Hand-written payloads in the vendors' documented response shapes."""

SHOPIFY_PAGE = {
    "data": {
        "orders": {
            "pageInfo": {"hasNextPage": False, "endCursor": "abc"},
            "nodes": [
                {   # prepaid, delivered, 10% discount; created 23:30 IST on 14 Jul = 18:00 UTC
                    "id": "gid://shopify/Order/1", "name": "#1001", "createdAt": "2026-07-14T18:00:00Z",
                    "cancelledAt": None, "displayFinancialStatus": "PAID", "displayFulfillmentStatus": "FULFILLED",
                    "tags": [], "paymentGatewayNames": ["Razorpay Secure"], "customer": {"id": "gid://shopify/Customer/9"},
                    "shippingAddress": {"provinceCode": "MH"},
                    "subtotalPriceSet": {"shopMoney": {"amount": "450.00", "currencyCode": "INR"}},
                    "totalDiscountsSet": {"shopMoney": {"amount": "50.00"}},
                    "totalShippingPriceSet": {"shopMoney": {"amount": "49.00"}},
                    "totalTaxSet": {"shopMoney": {"amount": "21.43"}},
                    "totalRefundedSet": {"shopMoney": {"amount": "0.00"}},
                    "totalPriceSet": {"shopMoney": {"amount": "499.00"}},
                    "lineItems": {"nodes": [
                        {"sku": "DP-MS-001", "quantity": 1, "originalUnitPriceSet": {"shopMoney": {"amount": "249.00"}},
                         "totalDiscountSet": {"shopMoney": {"amount": "25.00"}}},
                        {"sku": "DP-MS-003", "quantity": 1, "originalUnitPriceSet": {"shopMoney": {"amount": "251.00"}},
                         "totalDiscountSet": {"shopMoney": {"amount": "25.00"}}},
                    ]},
                },
                {   # COD order that came back (RTO)
                    "id": "gid://shopify/Order/2", "name": "#1002", "createdAt": "2026-07-14T06:00:00Z",
                    "cancelledAt": None, "displayFinancialStatus": "VOIDED", "displayFulfillmentStatus": "FULFILLED",
                    "tags": ["RTO"], "paymentGatewayNames": ["Cash on Delivery (COD)"], "customer": {"id": "gid://shopify/Customer/10"},
                    "shippingAddress": {"provinceCode": "UP"},
                    "subtotalPriceSet": {"shopMoney": {"amount": "1199.00"}},
                    "totalDiscountsSet": {"shopMoney": {"amount": "0.00"}},
                    "totalShippingPriceSet": {"shopMoney": {"amount": "0.00"}},
                    "totalTaxSet": {"shopMoney": {"amount": "128.46"}},
                    "totalRefundedSet": {"shopMoney": {"amount": "0.00"}},
                    "totalPriceSet": {"shopMoney": {"amount": "1199.00"}},
                    "lineItems": {"nodes": [
                        {"sku": "DP-GH-001", "quantity": 1, "originalUnitPriceSet": {"shopMoney": {"amount": "1199.00"}},
                         "totalDiscountSet": {"shopMoney": {"amount": "0.00"}}},
                    ]},
                },
                {   # cancelled
                    "id": "gid://shopify/Order/3", "name": "#1003", "createdAt": "2026-07-14T07:00:00Z",
                    "cancelledAt": "2026-07-14T08:00:00Z", "displayFinancialStatus": "REFUNDED", "displayFulfillmentStatus": "UNFULFILLED",
                    "tags": [], "paymentGatewayNames": ["Razorpay Secure"], "customer": None, "shippingAddress": None,
                    "subtotalPriceSet": {"shopMoney": {"amount": "99.00"}},
                    "totalDiscountsSet": {"shopMoney": {"amount": "0.00"}},
                    "totalShippingPriceSet": {"shopMoney": {"amount": "49.00"}},
                    "totalTaxSet": {"shopMoney": {"amount": "10.61"}},
                    "totalRefundedSet": {"shopMoney": {"amount": "148.00"}},
                    "totalPriceSet": {"shopMoney": {"amount": "148.00"}},
                    "lineItems": {"nodes": [
                        {"sku": "DP-MI-002", "quantity": 1, "originalUnitPriceSet": {"shopMoney": {"amount": "99.00"}},
                         "totalDiscountSet": {"shopMoney": {"amount": "0.00"}}},
                    ]},
                },
            ],
        }
    }
}

AMAZON_PAGE = {
    "orders": [
        {
            "orderId": "408-1111111-2222222", "createdTime": "2026-07-14T10:00:00Z", "lastUpdatedTime": "2026-07-15T10:00:00Z",
            "salesChannel": {"channelName": "AMAZON", "marketplaceId": "A21TJRUUN4KGV", "marketplaceName": "Amazon.in"},
            "fulfillment": {"fulfillmentStatus": "SHIPPED", "fulfilledBy": "AMAZON"},
            "payment": {"paymentExecutions": [{"paymentMethod": "COD", "paymentAmount": {"amount": "588.00", "currencyCode": "INR"}}]},
            "proceeds": {"grandTotal": {"amount": "588.00", "currencyCode": "INR"}},
            "recipient": {"deliveryAddress": {"stateOrRegion": "KA"}},
            "orderItems": [
                {"orderItemId": "1", "quantityOrdered": 2, "product": {"asin": "B0DPMS0004", "sellerSku": "DP-MS-004", "title": "Turmeric",
                 "price": {"unitPrice": {"amount": "294.00", "currencyCode": "INR"}}}},
            ],
        },
        {
            "orderId": "408-3333333-4444444", "createdTime": "2026-07-14T11:00:00Z", "lastUpdatedTime": "2026-07-14T12:00:00Z",
            "salesChannel": {"channelName": "AMAZON", "marketplaceId": "A21TJRUUN4KGV"},
            "fulfillment": {"fulfillmentStatus": "CANCELLED", "fulfilledBy": "MERCHANT"},
            "orderItems": [
                {"orderItemId": "2", "quantityOrdered": 1, "product": {"asin": "B0DPTE0001", "sellerSku": "DP-TE-001",
                 "price": {"unitPrice": {"amount": "313.00", "currencyCode": "INR"}}}},
            ],
        },
    ],
    "pagination": {},
}

GOOGLE_ADS_STREAM = [
    {
        "results": [
            {"campaign": {"resourceName": "customers/1/campaigns/5", "id": "5", "name": "Search | Brand", "advertisingChannelType": "SEARCH"},
             "metrics": {"impressions": "12000", "clicks": "640", "costMicros": "4160500000", "conversions": 41.5, "conversionsValue": 26560.0},
             "segments": {"date": "2026-07-14"}},
            {"campaign": {"resourceName": "customers/1/campaigns/6", "id": "6", "name": "PMax", "advertisingChannelType": "PERFORMANCE_MAX"},
             "metrics": {"impressions": "0", "clicks": "0", "costMicros": "0"},
             "segments": {"date": "2026-07-14"}},
        ],
        "fieldMask": "segments.date,campaign.id",
        "requestId": "r1",
    }
]

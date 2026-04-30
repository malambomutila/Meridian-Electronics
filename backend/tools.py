"""
OpenAI function-call definitions mirroring the 8 MCP tools.
Each definition is intentionally terse — the LLM fills in context from the system prompt.
"""

TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "list_products",
            "description": (
                "Browse Meridian's product catalog. Optionally filter by category "
                "(Computers, Monitors, Printers, Accessories, Networking) and/or active status."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {
                        "type": "string",
                        "description": "Product category to filter by.",
                        "enum": ["Computers", "Monitors", "Printers", "Accessories", "Networking"],
                    },
                    "is_active": {
                        "type": "boolean",
                        "description": "Pass true to show only in-stock/active products.",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_product",
            "description": "Get full details (price, stock, description) for a specific product SKU.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sku": {
                        "type": "string",
                        "description": "Product SKU, e.g. 'MON-0054'.",
                    }
                },
                "required": ["sku"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_products",
            "description": "Search the catalog by keyword (name or description, case-insensitive partial match).",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Search term, e.g. 'mechanical keyboard' or '4K monitor'.",
                    }
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "verify_customer_pin",
            "description": (
                "Authenticate a returning customer using their email and 4-digit PIN. "
                "Call this before accessing order history or placing orders. "
                "Returns the customer's name and ID on success."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "email": {"type": "string", "description": "Customer email address."},
                    "pin": {"type": "string", "description": "4-digit PIN code."},
                },
                "required": ["email", "pin"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_customer",
            "description": "Retrieve customer account details by customer ID (UUID).",
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_id": {"type": "string", "description": "Customer UUID."}
                },
                "required": ["customer_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_orders",
            "description": (
                "List orders for the authenticated customer. "
                "Optionally filter by status: draft, submitted, approved, fulfilled, or cancelled."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_id": {"type": "string", "description": "Customer UUID."},
                    "status": {
                        "type": "string",
                        "description": "Filter by order status.",
                        "enum": ["draft", "submitted", "approved", "fulfilled", "cancelled"],
                    },
                },
                "required": ["customer_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_order",
            "description": "Get full details of a specific order including all line items.",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "string", "description": "Order UUID."}
                },
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_order",
            "description": (
                "Place a new order for an authenticated customer. "
                "Inventory is validated and decremented atomically. "
                "Always confirm the full order (items, quantities, prices) with the customer before calling this."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_id": {"type": "string", "description": "Customer UUID."},
                    "items": {
                        "type": "array",
                        "description": "List of items to order.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "sku": {"type": "string"},
                                "quantity": {"type": "integer", "minimum": 1},
                                "unit_price": {"type": "string", "description": "Decimal as string, e.g. '166.85'."},
                                "currency": {"type": "string", "default": "USD"},
                            },
                            "required": ["sku", "quantity", "unit_price"],
                        },
                    },
                },
                "required": ["customer_id", "items"],
            },
        },
    },
]

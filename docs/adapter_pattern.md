
# Adapter Design Pattern

## 1. Files and Folders

- `app/integrations/adapter.py`
- `app/integrations/factory.py`
- `app/integrations/electroco.py`
- `app/integrations/aquaco.py`
- `app/integrations/topupnet.py`
- `app/payments/ports.py`
- `app/payments/timeout.py`
- `app/wiring.py`

## 2. Problem

Each biller has a different API, request format, and response format.

For example:
- ElectroCo uses REST/JSON.
- AquaCo uses a different API format and error responses.
- TopUpNet processes payments asynchronously.

PaymentService should not need to understand the differences between every biller.

## 3. Solution

We use the Adapter Design Pattern to provide one common interface for all biller integrations.

The `BillerGatewayAdapter` converts PayLink's requests into the format expected by each biller integration and handles the returned responses.

## 4. Main Components

| Component | Role |
|---|---|
| Client | PaymentService |
| Target Interface | BillerGateway Protocol |
| Adapter | BillerGatewayAdapter |
| Adaptees | ElectroCo, AquaCo, TopUpNet integrations |
| Factory | BillerIntegrationFactory |
| Timeout Wrapper | TimeoutGateway |

## 5. How It Works

1. PaymentService calls the common BillerGateway interface.
2. TimeoutGateway applies a timeout to the call.
3. BillerGatewayAdapter receives the request.
4. BillerIntegrationFactory selects the correct biller integration using the biller code.
5. The Adapter prepares the customer data and calls the selected integration.
6. The integration processes the payment and returns a result.
7. The Adapter handles the result and returns the biller reference or raises BillerRefused.

### Flow

```text
PaymentService
      |
      v
BillerGateway Protocol
      |
      v
TimeoutGateway
      |
      v
BillerGatewayAdapter
      |
      v
BillerIntegrationFactory
      |
      v
+-----------+-----------+-----------+
|           |           |           |
ElectroCo  AquaCo    TopUpNet
```

## 6. Important Code

### A. Target Interface

File: `app/payments/ports.py`

```python
class BillerGateway(Protocol):

    def inquire(self, service: Service, fields: dict) -> Decimal:
        ...

    def pay(self, service: Service, payment) -> str | None:
        ...

    def query(self, service: Service, payment) -> bool | None:
        ...
```

This Protocol defines the common operations that PaymentService expects from any biller gateway.

### B. Adapter

File: `app/integrations/adapter.py`

```python
class BillerGatewayAdapter:

    def __init__(self, inquiry_amount="350.00"):
        self.inquiry_amount = Decimal(inquiry_amount)

    def inquire(self, service, fields):
        if not fields:
            raise BillerRefused("Customer information is required")

        return self.inquiry_amount

    def pay(self, service, payment):
        integration = BillerIntegrationFactory.get_integration(
            service.biller_code
        )

        customer_data = dict(payment.fields)

        result = integration.pay(
            service_code=service.service_code or service.id,
            amount=payment.amount,
            customer_data=customer_data,
        )

        if not result.get("success"):
            raise BillerRefused(
                result.get("message", "Biller refused payment")
            )

        if result.get("status") == "PENDING":
            payment.biller_reference = result.get("biller_reference")
            return None

        return result.get("biller_reference")
```

The Adapter:
- Selects the correct biller integration.
- Prepares customer data.
- Calls the integration using its expected parameters.
- Converts unsuccessful responses into BillerRefused.
- Handles pending payments by saving the biller reference.

Note: The actual implementation also supports a generic mock reference for unknown billers and maps a single input field to `customer_number` when needed.

### C. Timeout Wrapper

File: `app/payments/timeout.py`

```python
class TimeoutGateway:

    def __init__(self, gateway, seconds: float = 10.0):
        self.gateway = gateway
        self.seconds = seconds
```

TimeoutGateway wraps the Adapter and gives each biller call a deadline of 10 seconds.

It is a separate wrapper, not the Adapter itself.

### D. Dependency Injection

File: `app/wiring.py`

```python
gateway=TimeoutGateway(
    BillerGatewayAdapter(),
    seconds=10.0
)
```

This connects the Adapter to the PaymentService through the common gateway interface.

## 7. Advantages

- Loose Coupling: PaymentService does not depend on individual biller implementations.
- Consistency: All billers are accessed through one common interface.
- Extensibility: New billers can be integrated without changing PaymentService.
- Maintainability: Biller-specific logic stays inside the integration layer.
- Separation of Concerns: Each component has a clear responsibility.

## 8. Limitations

- Inquiry currently returns a fixed mock amount of 350.00.
- Query currently returns None because real biller query endpoints are not implemented.
- Unknown billers receive a generic mock reference, not a real payment.
- Customer field mapping currently has limited fallback logic.
- New billers must be registered in the integration factory.

## 9. Conclusion

The Adapter Design Pattern allows PayLink to integrate multiple billers with different APIs through one common interface.

It keeps PaymentService independent of biller-specific implementation details and makes adding or modifying integrations easier.

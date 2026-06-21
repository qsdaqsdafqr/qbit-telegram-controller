"""Authorization boundary for Telegram users."""

from .service import AuthorizationService, UnauthorizedAccess

__all__ = ["AuthorizationService", "UnauthorizedAccess"]

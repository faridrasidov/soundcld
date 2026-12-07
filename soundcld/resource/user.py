"""
User Object
"""
from dataclasses import dataclass
from datetime import datetime

from soundcld.resource.base import BaseData
from soundcld.resource.visual import Visuals


@dataclass
class Product(BaseData):
    """
    Product ID
    """
    id: str


@dataclass
class CreatorSubscription(BaseData):
    """
    Subscription Kind
    """
    product: Product


@dataclass
class Badges(BaseData):
    """
    User Badges
    """
    pro: bool
    pro_unlimited: bool
    verified: bool


@dataclass
class BasicUser(BaseData):
    """
    User With Partial Information
    """
    avatar_url: str | None
    first_name: str | None
    followers_count: int | None
    full_name: str | None
    id: int
    kind: str
    last_modified: datetime | None
    last_name: str | None
    permalink: str
    permalink_url: str
    uri: str
    urn: str
    username: str | None
    verified: bool
    city: str | None
    country_code: str | None
    badges: Badges
    station_urn: str | None
    station_permalink: str | None


@dataclass
class User(BasicUser):
    """
    User With Full Information
    """
    comments_count: int | None
    created_at: datetime | None
    creator_subscriptions: tuple[CreatorSubscription, ...]
    creator_subscription: CreatorSubscription
    description: str | None
    followings_count: int
    groups_count: int
    likes_count: int | None
    playlist_likes_count: int | None
    playlist_count: int
    reposts_count: int | None
    track_count: int
    visuals: Visuals | None


@dataclass
class MissingUser(BaseData):
    """
    Deleted User
    """
    id: int
    kind: str


@dataclass
class UserStatus(BaseData):
    """
    Status of Authenticated User
    """
    status: str
    timestamp: str


@dataclass
class UserEmail(BaseData):
    """
    Email Address Associated To User
    """
    address: str
    confirmed: bool
    id: int
    kind: str
    last_modified: datetime
    primary: bool
    urn: str
    user_id: str

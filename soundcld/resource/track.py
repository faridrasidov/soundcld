"""
Track Object
"""
from dataclasses import dataclass
from datetime import datetime

from soundcld.resource.base import BaseData, BaseItem
from soundcld.resource.user import BasicUser, User
from soundcld.resource.visual import Visuals


@dataclass
class Format(BaseData):
    """
    The Track's Transcoding Format
    """
    protocol: str
    mime_type: str


@dataclass
class Transcoding(BaseData):
    """
    Available Transcoding For Track
    """
    url: str
    preset: str
    duration: int
    snipped: bool
    format: Format
    quality: str


@dataclass
class Media(BaseData):
    """
    List Of Available Transcodings
    """
    transcodings: tuple[Transcoding, ...]


@dataclass
class PublisherMetadata(BaseData):
    """
    Publisher info
    """
    id: str
    urn: str
    contains_music: bool


@dataclass
class BaseTrack(BaseItem):
    """
    Track With Base Information
    """
    caption: str | None
    comment_count: int | None
    commentable: bool
    downloadable: bool
    download_count: int | None
    full_duration: int
    has_downloads_left: bool
    media: Media
    monetization_model: str
    playback_count: int | None
    policy: str
    purchase_title: str | None
    purchase_url: str | None
    state: str
    station_permalink: str | None
    station_urn: str | None
    streamable: bool
    track_authorization: str
    urn: str
    visuals: Visuals | None
    waveform_url: str


@dataclass
class Track(BaseTrack):
    """
    Track With Full User Information
    """
    user: User


@dataclass
class BasicTrack(BaseTrack):
    """
    Track With Partial User Information
    """
    user: BasicUser


@dataclass
class MiniTrack(BaseData):
    """
    Track With Minimal Info
    """
    id: int
    kind: str
    monetization_model: str
    policy: str


@dataclass
class CommentTrack(BaseData):
    """
    Track Comment With Partial User Info
    """
    artwork_url: str | None
    caption: str | None
    id: int
    kind: str
    last_modified: datetime
    permalink: str
    permalink_url: str
    public: bool
    secret_token: str | None
    sharing: str
    title: str
    uri: str
    urn: str
    user_id: int
    full_duration: int
    duration: int
    display_date: datetime
    media: Media
    station_urn: str | None
    station_permalink: str | None
    track_authorization: str
    monetization_model: str
    policy: str
    user: BasicUser

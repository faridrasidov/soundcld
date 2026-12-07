"""
Album/Playlist Object
"""
from dataclasses import dataclass
from datetime import datetime

from soundcld.resource.base import BaseItem
from soundcld.resource.track import BasicTrack, MiniTrack, Track
from soundcld.resource.user import BasicUser, User


@dataclass
class BaseAlbumPlaylist(BaseItem):
    """
    Playlist/Album With Base Info
    """
    managed_by_feeds: bool
    set_type: str | None
    is_album: bool
    published_at: datetime | None
    track_count: int
    tracks: tuple[Track | BasicTrack | MiniTrack, ...]


@dataclass
class AlbumPlaylist(BaseAlbumPlaylist):
    """
    Playlist/Album With Full User Info
    """
    user: User


@dataclass
class BasicAlbumPlaylist(BaseAlbumPlaylist):
    """
    Playlist/Album With Partial User Info
    """
    user: BasicUser


@dataclass
class AlbumPlaylistNoTracks(BaseItem):
    """
    Playlist/Album With No Track Info
    """
    managed_by_feeds: bool
    track_count: int
    set_type: str | None
    is_album: bool
    published_at: datetime | None
    user: BasicUser

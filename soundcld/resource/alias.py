"""
Aliases For Common Objects
"""
from typing import Union

from soundcld.resource.like import PlaylistLike, TrackLike
from soundcld.resource.playlist_album import AlbumPlaylist, BasicAlbumPlaylist
from soundcld.resource.stream_repost import (
    PlaylistStreamItem,
    PlaylistStreamRepostItem,
    TrackStreamItem,
    TrackStreamRepostItem,
)
from soundcld.resource.track import BasicTrack, Track
from soundcld.resource.user import BasicUser, User

SearchItem = Union[
    Track, BasicTrack,
    User, BasicUser,
    AlbumPlaylist, BasicAlbumPlaylist]

Like = Union[TrackLike, PlaylistLike]

RepostItem = Union[TrackStreamRepostItem, PlaylistStreamRepostItem]

StreamItem = Union[
    TrackStreamItem, TrackStreamRepostItem,
    PlaylistStreamItem, PlaylistStreamRepostItem]

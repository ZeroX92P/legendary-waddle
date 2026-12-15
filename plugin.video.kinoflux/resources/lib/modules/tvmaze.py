# -*- coding: utf-8 -*-

"""
KinoFlux Add-on

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program.  If not, see <http://www.gnu.org/licenses/>.
"""


import json
import urllib.parse

from resources.lib.modules import cache, client


class tvMaze:
    def __init__(self, show_id=None):
        self.api_url = "https://api.tvmaze.com/%s%s"
        self.show_id = show_id

    def showID(self, show_id=None):
        if show_id is not None:
            self.show_id = show_id
            return show_id

        return self.show_id

    def request(self, endpoint, query=None):
        try:
            # Encode the queries, if there is any...
            if query:
                query_str = "?" + urllib.parse.urlencode(query)
            else:
                query_str = ""

            # Make the request
            request_url = self.api_url % (endpoint, query_str)

            # Send the request and get the response
            # Get the results from cache if available
            response = cache.get(client.request, 24, request_url)
            if not response:
                return {}

            # Return the result as a dictionary/list
            return json.loads(response)
        except Exception:
            pass

        return {}

    def showLookup(self, type, id):
        try:
            result = self.request("lookup/shows", {type: id})

            # Storing the show id locally
            if isinstance(result, dict) and "id" in result:
                self.show_id = result["id"]

            return result
        except Exception:
            pass

        return {}

    def shows(self, show_id=None, embed=None):
        try:
            if not self.showID(show_id):
                return {}

            params = {"embed": embed} if embed else None
            result = self.request("shows/%d" % int(self.show_id), params)

            # Storing the show id locally
            if isinstance(result, dict) and "id" in result:
                self.show_id = result["id"]

            return result
        except Exception:
            pass

        return {}

    def showSeasons(self, show_id=None):
        try:
            if not self.showID(show_id):
                return []

            result = self.request("shows/%d/seasons" % int(self.show_id))

            if isinstance(result, list) and len(result) > 0 and "id" in result[0]:
                return result
        except Exception:
            pass

        return []

    def showSeasonList(self, show_id):
        return {}

    def showEpisodeList(self, show_id=None, specials=False):
        try:
            if not self.showID(show_id):
                return []

            result = self.request(
                "shows/%d/episodes" % int(self.show_id),
                {"specials": 1} if specials else None,
            )

            if isinstance(result, list) and len(result) > 0 and "id" in result[0]:
                return result
        except Exception:
            pass

        return []

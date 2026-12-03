"""Set up a Daytone player through the Home Assistant UI."""
import re

from aiohttp import ClientError
import probatio as vol

from homeassistant import config_entries
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType
from homeassistant.helpers.update_coordinator import UpdateFailed

from . import DOMAIN, DaytoneClient, panel_url


class DaytoneConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    async def async_step_user(self, user_input=None):
        return await self._async_settings("user", user_input)

    async def async_step_reconfigure(self, user_input=None):
        return await self._async_settings("reconfigure", user_input, self._get_reconfigure_entry())

    async def async_step_reauth(self, entry_data):
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        return await self._async_settings("reauth_confirm", user_input, self._get_reauth_entry())

    async def _async_settings(self, step, user_input, entry=None):
        errors = {}
        if user_input is not None:
            try:
                url = panel_url(user_input["url"])
                token = user_input["token"].strip()
                state = await DaytoneClient(self.hass, url, token).request()
                device = state.get("device_id")
                if not isinstance(device, str) or not re.fullmatch(r"[a-f0-9]{32}", device):
                    raise UpdateFailed("Missing Daytone device ID")
            except ConfigEntryAuthFailed:
                errors["base"] = "invalid_auth"
            except (ClientError, TimeoutError, UpdateFailed):
                errors["base"] = "cannot_connect"
            except ValueError:
                errors["base"] = "invalid_url"
            else:
                await self.async_set_unique_id(device)
                data = {"url": url, "token": token}
                if entry is not None:
                    self._abort_if_unique_id_mismatch()
                    return self.async_update_reload_and_abort(entry, data_updates=data)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="Daytone", data=data)
        schema = {
            vol.Required("url", description={"suggested_value": entry.data["url"]} if entry else None): str,
            vol.Required("token"): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
        }
        return self.async_show_form(step_id=step, data_schema=vol.Schema(schema), errors=errors)

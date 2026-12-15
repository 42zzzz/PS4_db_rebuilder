from datetime import datetime

_appinfo = {}

_appinfo["#_access_index"] = "67"
_appinfo["#_last_access_time"] = "2018-07-27 15:04:39.822"
_appinfo["#_contents_status"] = "0"
_appinfo["#_mtime"] = "2018-07-27 15:04:40.635"
_appinfo["#_update_index"] = "74"
_appinfo["#exit_type"] = "0"
_appinfo["ATTRIBUTE_INTERNAL"] = "0"
_appinfo["DISP_LOCATION_1"] = "0"
_appinfo["DISP_LOCATION_2"] = "0"
_appinfo["DOWNLOAD_DATA_SIZE"] = "0"
_appinfo["FORMAT"] = "obs"
_appinfo["PARENTAL_LEVEL"] = "1"
_appinfo["SERVICE_ID_ADDCONT_ADD_1"] = "0"
_appinfo["SERVICE_ID_ADDCONT_ADD_2"] = "0"
_appinfo["SERVICE_ID_ADDCONT_ADD_3"] = "0"
_appinfo["SERVICE_ID_ADDCONT_ADD_4"] = "0"
_appinfo["SERVICE_ID_ADDCONT_ADD_5"] = "0"
_appinfo["SERVICE_ID_ADDCONT_ADD_6"] = "0"
_appinfo["SERVICE_ID_ADDCONT_ADD_7"] = "0"
_appinfo["SYSTEM_VER"] = "33751040"
_appinfo["USER_DEFINED_PARAM_1"] = "0"
_appinfo["USER_DEFINED_PARAM_2"] = "0"
_appinfo["USER_DEFINED_PARAM_3"] = "0"
_appinfo["USER_DEFINED_PARAM_4"] = "0"
_appinfo["_contents_ext_type"] = "0"
_appinfo["_contents_location"] = "0"
_appinfo["_current_slot"] = "0"
_appinfo["_disable_live_detail"] = "0"
_appinfo["_hdd_location"] = "0"
_appinfo["_path_info"] = "3113537756987392"
_appinfo["_path_info_2"] = "0"
_appinfo["_size_other_hdd"] = "0"
_appinfo["_sort_priority"] = "100"
_appinfo["_uninstallable"] = "1"
_appinfo["_view_category"] = "0"
_appinfo["_working_status"] = "0"

# Fallbacks for param.sfo keys some games do not have.
_SFO_DEFAULTS = {
    "APP_TYPE": "0",
    "APP_VER": "00.00",
    "ATTRIBUTE": "0",
    "CATEGORY": "gd",
    "VERSION": "00.00",
}
_SFO_REQUIRED = ("CONTENT_ID", "TITLE", "TITLE_ID")


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def get_pseudo_appinfo(sfo, size):
    info = dict(_appinfo)

    now = _now()
    info["#_last_access_time"] = now
    info["#_mtime"] = now

    title_id = sfo["TITLE_ID"]
    info["#_size"] = "%d" % size
    info["_org_path"] = "/user/app/%s" % title_id
    info["_metadata_path"] = "/user/appmeta/%s" % title_id

    for key in _SFO_REQUIRED:
        info[key] = sfo[key]
    for key, default in _SFO_DEFAULTS.items():
        info[key] = sfo[key] if key in sfo else default

    return info

"""
Operation-type taxonomy for every registered Cartogen AI tool.

Closes half of point 20's real gap in
docs/QGIS_PRODUCTION_ARCHITECTURE_REVIEW_2026-09-04.md: "No READ/CREATE/
MODIFY/DELETE/PUBLISH taxonomy exists in code -- that part is a genuine
real gap, unchanged." (The other half -- a snapshot/rollback mechanism
for partial multi-step failure -- is models/transactions.py; see that
module's docstring for what it does and does not cover.)

Five categories, defined by their effect on project/external state, not
by how "risky" a tool sounds:

READ    Inspects or queries live project state or an external source.
        Never persists anything new. Feature *selection* and canvas
        zoom/pan are treated as READ here even though they are technically
        QGIS API calls that change object state -- QGIS does not persist
        either one into a saved project, so there is nothing for a
        rollback mechanism to ever need to undo.

CREATE  Adds something QGIS did not have before: a new layer, print
        layout, map theme, workflow preset, saved style file, agent plan,
        or memory note. The reverse of a CREATE is always "remove the
        thing that was just added" -- never a data-loss risk to anything
        that existed before the call. See transactions.py for the one
        sub-case (a newly added layer) this codebase can undo generically
        right now.

MODIFY  Changes a property of something that already existed: an existing
        layer's fields, geometry, renderer/style, name, visibility, draw
        order, subset filter, labeling, or tracked QA-gate/sensitivity
        metadata; an existing task or print-layout item's state. Only
        reversible if the prior value was captured before the call --
        this codebase does not yet do that generically (see
        transactions.py's docstring for why that is a real, separate,
        unbuilt piece of work, not a small addition).

DELETE  Removes or unconditionally replaces project state in a way this
        taxonomy cannot recover: removing a layer outright, or replacing
        the whole project with a different one (explicitly documented as
        "Destructive: any unsaved changes are lost").
        `execute_pyqgis_script` is also classified here even though most
        invocations of it are harmless -- arbitrary code can perform any
        of the other four categories' effects at once (or things outside
        all four), so this label reflects the ceiling of what it could
        do, not a typical call. The AST sandbox (point 19) is the actual
        control on this tool; this classification is informational only,
        it does not add or replace any gate.

PUBLISH Writes a human-facing artifact to disk: an exported vector/CSV
        file, a printed map image, a chart, a Word/HTML report or
        dashboard, a provenance sidecar, a saved .qml style, or the QGIS
        project file itself. Never mutates layer data in the live
        project, but the artifact can immediately leave the machine
        (email, upload, print) the moment it is written, which is a
        materially different risk shape than CREATE/MODIFY -- hence its
        own category rather than folding it into one of those two.

This module is deliberately hand-reviewed against the actual source of
every tool below (see the 2026-09-07 session notes for the verification
method: static analysis for addMapLayer/removeMapLayer/addAttribute/
setCustomProperty/file-write call sites, cross-checked against each
tool's own description, with every ambiguous case read in full), not
inferred at runtime from tool names. A name-based guess is exactly the
kind of unverified shortcut this project's own reconciliation lesson
(see the Obsidian vault's DECISION_LOG.md, 2026-09-05) warned against for
safety-relevant classification.

`tests/test_tool_operations.py` asserts this dict's keys exactly match
`TOOL_REGISTRY`'s keys (both directions) -- a new tool with no entry
here, or a stale entry for a removed tool, fails the suite instead of
silently going unclassified.
"""

READ = "READ"
CREATE = "CREATE"
MODIFY = "MODIFY"
DELETE = "DELETE"
PUBLISH = "PUBLISH"

VALID_OPERATION_TYPES = frozenset({READ, CREATE, MODIFY, DELETE, PUBLISH})

TOOL_OPERATION_TYPES = {
    # -- analysis_tools.py --
    # These four all take an optional output_field: when given, the
    # composite score/classification is written back onto the input
    # layer via QgsVectorDataProvider.addAttributes/changeAttributeValues
    # (see _write_scores_to_layer / _write_presence_gap_status_to_layer /
    # _write_damage_severity_to_layer). Classified MODIFY for the
    # capability, even on a call that omits output_field.
    "calculate_severity_index": MODIFY,
    "calculate_presence_gap": MODIFY,
    "calculate_population_in_need": MODIFY,
    "calculate_damage_exposure_severity": MODIFY,
    "forecast_trend": READ,
    "find_tools": READ,
    "run_steps": READ,   # the container itself changes nothing; each inner step is classified and gated on its own
    "split_lines_by_zones": CREATE,
    "generate_contours": CREATE,
    "fetch_dem": CREATE,
    "analyze_incident_trend": READ,

    # -- dataset_status_tools.py --
    "get_dataset_status": READ,
    "set_dataset_status": MODIFY,
    "advance_dataset_status": MODIFY,

    # -- db_and_workflow_tools.py --
    # "read-only" describes the SQL statement guard, not the QGIS project
    # effect: both the PostGIS and virtual-provider branches call
    # QgsProject.instance().addMapLayer() on the query result.
    "execute_read_only_sql": CREATE,
    "save_workflow_preset": CREATE,
    "load_workflow_preset": READ,

    # -- export_tools.py --
    "export_layer": PUBLISH,
    "export_to_csv": PUBLISH,
    "export_hecras_geometry": PUBLISH,      # PLAN-075 C5: writes the HEC-RAS import file and the results file to disk (overwrite-confirmed)
    "export_layers_to_dxf": PUBLISH,
    "export_layers_to_spreadsheet": PUBLISH,
    "print_map": PUBLISH,
    "generate_report": PUBLISH,
    # Returns a markdown string only -- no file write, no project mutation.
    "generate_spatial_report": READ,
    "generate_html_dashboard": PUBLISH,
    "generate_temporal_dashboard": PUBLISH,
    "export_temporal_animation_frames": PUBLISH,

    # -- humanitarian_tools.py --
    "search_hdx_datasets": READ,
    "compare_with_hecras_results": READ,    # PLAN-075 C5: reads two result files and reports differences; adds no layer and changes nothing
    "compare_flood_depth_rasters": READ,    # reads two depth rasters and reports agreement; adds no layer and changes nothing
    "calculate_design_flood": READ,      # PLAN-075 B: pure computation from the caller's stated inputs; adds no layer and changes nothing
    "plan_flood_study_data": READ,       # PLAN-075: answers from coordinates which open sources cover a study area and what only a local authority holds; changes nothing
    "fetch_fts_funding_data": READ,
    # Returns a JSON feature summary only; does not add a layer.
    "fetch_osm_features": READ,
    "ingest_osm_features": CREATE,
    "fetch_hdx_admin_boundaries": CREATE,
    "load_hdx_resource": CREATE,
    "fetch_atlas14_rainfall": READ,         # one read-only NOAA request; adds no layer
    "get_usgs_peak_flows": READ,            # one read-only USGS request; adds no layer
    "fetch_usgs_gauges": CREATE,
    "fetch_usgs_basin_outline": CREATE,
    "check_watershed_second_surface": READ,
    "fetch_national_stream_network": CREATE,
    "fetch_nhd_flowlines": CREATE,
    "fetch_worldcover": CREATE,             # a downloaded land-cover raster added as a new layer; changes no existing layer
    "fetch_soilgrids_texture": READ,        # one read-only ISRIC request; adds no layer
    "fetch_hapi_data": CREATE,             # OCHA HAPI figures as a new layer (a joined copy of the boundaries, a table or points); changes no existing layer
    "fetch_internet_outage_events": READ,      # one read-only IODA request; adds no layer
    "find_copernicus_ems_activations": READ,   # one read-only EMS request; adds no layer
    "load_copernicus_ems_activation": CREATE,  # new layers from one activation; changes no existing layer
    "find_hdx_security_datasets": READ,     # one read-only HDX search; adds no layer
    "find_hdx_official_datasets": READ,     # one read-only HDX search; adds no layer
    "fetch_building_footprints": CREATE,
    "fetch_geoboundaries": CREATE,
    "fetch_worldpop_population": CREATE,

    # -- hazard_monitoring_tools.py -- live hazard data (NASA FIRMS/EONET, GDACS). Same CREATE
    # bucket as the fetch_* tools above: adds something QGIS did not have before, a layer.
    # (Repeat calls REPLACE that layer's features in place rather than appending -- an
    # implementation detail of these specific tools, not a different operation type.)
    "fetch_nasa_active_fires": CREATE,
    "fetch_nasa_eonet_events": CREATE,
    "fetch_gdacs_disaster_alerts": CREATE,
    "fetch_usgs_earthquakes": CREATE,
    "fetch_ucdp_conflict_events": CREATE,
    "find_incident_reports": CREATE,
    "search_fact_checks": READ,
    "generate_situation_dashboard": PUBLISH,
    # Both may create a brand-new point layer, or append to an
    # already-existing one of the same name (explicit in add_point_layer's
    # own description) -- the static label can't distinguish those two
    # cases, so it's set to the more common/first-use case. transactions.py
    # resolves the ambiguity per-call by diffing the project's actual
    # layer set rather than trusting this label.
    "add_incident_point": CREATE,
    "add_point_layer": CREATE,
    "create_empty_layer": CREATE,   # M1: adds a new layer (and a file when file_path is given, behind the overwrite preview)
    "add_basemap": CREATE,          # M1: adds a tile layer; fetched by QGIS, not by the plugin
    "add_web_layer": CREATE,
    "raster_calculator": CREATE,        # M7: new raster file from QGIS's own calculator grammar; no input layer changes
    "calculate_spectral_index": CREATE, # R3-1: new Float32 raster from band layers; no input layer changes
    "raster_time_series_stats": CREATE, # R3-3: new Float32 raster (mean, trend per year or anomaly) from rasters; no input layer changes
    "calculate_change_matrix": CREATE,  # R3-4: two new table layers (transitions, per-class summary) and a chart from two class rasters; no input layer changes
    "create_zoning_map": CREATE,  # R3-5: new polygon layer of zones from rasters; no input layer changes
    "calculate_spatial_autocorrelation": CREATE,  # R2-1: global Moran and, on request, a NEW local-result layer; the input layer is never changed
    "analyze_hotspots_gi_star": CREATE,  # R2-2: a NEW layer with the Gi* z, p, corrected p and hot/cold class; the input layer is never changed
    "detect_spatial_clusters": CREATE,  # R2-3: a NEW layer of cluster circles; the input layer is never changed
    "calculate_health_rates": CREATE,  # R2-4: a NEW layer of rates, relative risk, SMR, smoothed rate and a small-number flag; the input layer is never changed
    "apply_public_health_look": MODIFY,  # R2-5: only changes how a layer is drawn (rate, cluster, lisa, hotspot looks)
    "copy_features_between_layers": MODIFY,   # R9-4: adds features to an existing layer behind a preview with the field mapping, one undoable edit command
    "reshape_geometry": MODIFY,         # R9-3: changes one feature's geometry behind a preview, one undoable edit command
    "reverse_line": MODIFY,             # R9-3: reverses line direction in place behind a preview
    "trim_extend_lines": MODIFY,        # R9-3: moves line ends onto other lines within a tolerance behind a preview
    "offset_curve": CREATE,             # R9-3: parallel copies of lines as a new layer, input untouched
    "edit_parts_and_rings": MODIFY,     # R9-2: changes one feature's geometry (add or delete a part, cut, fill or delete a hole) behind a preview, one undoable edit command
    "edit_vertices": MODIFY,            # R9-1: changes one feature's geometry (add, move or delete a vertex) behind a preview, one undoable edit command
    "extract_stream_network": CREATE,   # R4: adds a stream line layer from a DEM; changes no existing layer
    "calculate_water_surface_profile": CREATE,   # PLAN-075 C: adds a modelled depth raster, depth-class polygons and a cross-section layer; changes no existing layer
    "calculate_hand": CREATE,           # R4: adds a HAND raster; changes no existing layer
    "flood_footprint_bathtub": CREATE,  # R4: adds a depth raster and a depth-class polygon layer (a static scenario); changes no existing layer
    "delineate_subbasins": CREATE,      # R4: adds a sub-basin polygon layer from a DEM; changes no existing layer
    "apply_engineering_look": MODIFY,   # R4: changes how a cut and fill or HAND raster is drawn, not its values
    "viewshed_analysis": CREATE,        # R4: adds a visible-cells raster from a DEM; changes no existing layer
    "calculate_cut_fill": CREATE,       # R4: adds a difference raster; changes no existing layer
    "delineate_watershed": CREATE,      # S1: adds basin / flow-path / outlet layers; reads a DEM, changes no existing layer
    "web_research": READ,               # network only; touches no project state
    "find_processing_algorithm": READ,
    "create_layer_group": CREATE,
    "move_layers_to_group": MODIFY,
    "set_group_options": MODIFY,
    "set_map_view": READ,               # canvas view is not persisted into the project (same reasoning as zoom_to_layer)
    "set_project_crs": MODIFY,
    "assign_layer_crs": MODIFY,
    "create_bookmark": CREATE,
    "list_bookmarks": READ,
    "go_to_bookmark": READ,
    "set_project_properties": MODIFY,
    "measure_distance": READ,
    "select_by_expression": READ,       # M3: selection is not persisted into a saved project (see READ above)
    "select_all_features": READ,
    "clear_selection": READ,
    "delete_features": DELETE,
    "set_attribute_value": MODIFY,
    "add_field": MODIFY,
    "rename_field": MODIFY,
    "set_layer_filter": MODIFY,         # changes what the layer shows; the stored data is untouched
    "transform_features": MODIFY,
    "merge_features": DELETE,           # deletes all but the first merged feature
    "split_features_by_line": MODIFY,
    "undo_manual_edit": MODIFY,
    "redo_manual_edit": MODIFY,
    "change_field_type": MODIFY,
    "set_layer_editing": MODIFY,
    "delete_field": DELETE,
    "add_feature_from_wkt": MODIFY,     # adds a feature to an existing layer
    "find_broken_layers": READ,
    "repair_layer_source": MODIFY,
    "save_layer_as": PUBLISH,

    # -- imagery_extraction.py --
    "extract_features_from_imagery": CREATE,

    # -- layout_tools.py --
    # Always adds a new QgsPrintLayout to the project's layout manager;
    # optionally also exports it to a file if output_path is given. The
    # layout-creation half is treated as primary.
    "create_print_layout": CREATE,
    "list_layouts": READ,
    "export_layout_atlas": PUBLISH,
    "list_layout_items": READ,
    "update_layout_item_text": MODIFY,
    "add_layout_item": MODIFY,          # M5: adds an item to an existing layout (the layout is what changes)
    "edit_layout_item": MODIFY,
    "set_layout_map": MODIFY,
    "set_layout_page": MODIFY,
    "save_layout_template": PUBLISH,
    "load_layout_template": CREATE,
    "export_layout": PUBLISH,

    # -- logistics_tools.py --
    "optimal_hub_siting": READ,
    "location_allocation": READ,
    "optimize_delivery_route": CREATE,
    "calculate_service_area": CREATE,
    "classify_facilities_by_access": CREATE,
    "travel_time_matrix": READ,
    "population_access_gap": CREATE,
    # Calls buffer_analysis() internally to build its risk-corridor layer,
    # then styles that new layer -- so this is a CREATE, not just a style
    # change on an existing layer.
    "score_route_incident_risk": CREATE,

    # -- monitoring_tools.py --
    # Replays an arbitrary saved tool sequence -- its real operation type
    # depends entirely on the preset's own contents. Classified MODIFY as
    # a deliberately conservative default for a composite/meta tool, not
    # a claim that every run only modifies existing state.
    "run_monitoring_workflow": MODIFY,
    "schedule_recurring_workflow": CREATE,
    "stop_recurring_workflow": DELETE,
    "list_scheduled_workflows": READ,

    # -- multimodal_remote_sensing.py --
    "search_stac_satellite_imagery": READ,
    # Saves a temp screenshot for the model's own visual inspection --
    # transient working data, not a human-facing deliverable.
    "inspect_canvas_visually": READ,
    "calculate_raster_change_detection": CREATE,

    # -- pcode_validation_tools.py --
    "check_pcode_uniqueness": READ,
    "check_pcode_hierarchy": READ,

    # -- project_tools.py --
    "save_project": PUBLISH,
    # "Destructive: any unsaved changes are lost" -- replaces the whole
    # project, the highest-risk tier in this taxonomy.
    "load_project": DELETE,
    "create_map_theme": CREATE,
    # Restores a saved theme's layer visibility/style onto the CURRENT
    # project -- changes existing layers' properties, doesn't add new ones.
    "apply_map_theme": MODIFY,
    "list_map_themes": READ,
    "create_project_folder_structure": CREATE,
    # Only ever creates NEW empty folders (os.makedirs(exist_ok=True), skips anything that
    # already exists) -- never overwrites or deletes a file or folder. IMPLEMENTATION_TRACKER.md
    # SS1.7, option (c): opt-in scaffolding, not something this agent should call unprompted.

    # -- provenance_tools.py --
    "get_provenance_record": READ,
    "write_provenance_sidecar": PUBLISH,
    "write_workflow_report": PUBLISH,
    "export_workflow_file": PUBLISH,

    # -- qa_checklist_tools.py --
    "generate_map_product_qa_checklist": READ,

    # -- raster_tools.py --
    "calculate_ndvi": CREATE,
    "calculate_ndwi": CREATE,
    "weighted_overlay_analysis": CREATE,
    "calculate_ndre": CREATE,
    "hillshade": CREATE,
    "slope_analysis": CREATE,
    "aspect_analysis": CREATE,
    "zonal_statistics": READ,
    "raster_clip": CREATE,
    "unsupervised_classification": CREATE,
    "supervised_classification": CREATE,
    "histogram_equalization": CREATE,
    "mosaic_rasters": CREATE,
    "band_composite": CREATE,
    "pan_sharpening": CREATE,
    "interpolate_surface": CREATE,
    "elevation_profile": READ,
    "georeference_image": CREATE,
    "estimate_population_exposure": READ,
    "apply_raster_stretch": MODIFY,
    "create_shaded_relief": CREATE,

    # -- reporting_tools.py --
    "generate_chart": PUBLISH,
    "chart_field_by_category": PUBLISH,  # LR-24: reads a layer, writes a PNG like generate_chart; changes no layer
    "extract_pdf_tables": READ,
    "extract_word_tables": READ,
    "load_3w_data": READ,
    "aggregate_data": READ,
    # Calls generate_chart() internally -- writes a PNG the same way.
    "generate_sector_coverage_report": PUBLISH,

    # -- schema_contract_tools.py --
    "list_schema_contracts": READ,
    "validate_schema": READ,

    # -- sensitivity_tools.py --
    "set_layer_sensitivity": MODIFY,
    "get_layer_sensitivity": READ,

    # -- confidence_tools.py --
    "set_layer_confidence": MODIFY,
    "get_layer_confidence": READ,

    # -- data_export_tools.py -- writes a new file to disk, same category as
    # export_layer/export_to_csv above.
    "export_stored_data": PUBLISH,

    # -- processing_allowlist_tools.py -- adds a new in-memory layer, same
    # category as the ~18 vector-tools functions it's a generalized form of.
    "run_allowlisted_processing_algorithm": CREATE,

    # -- impedance_tools.py -- writes a field onto the existing road network
    # layer in place, same category as field_calculator/calculate_area.
    "build_composite_impedance_field": MODIFY,
    "apply_network_barriers": MODIFY,
    "evaluate_forecast_trigger": READ,
    "generate_mapping_task_grid": CREATE,
    "design_sampling_frame": CREATE,
    "calculate_mcda_ranking": MODIFY,
    "aggregate_survey_indicator": READ,
    "apply_humanitarian_look": MODIFY,
    "calculate_allocation_envelope": MODIFY,
    "import_humanitarian_table": MODIFY,
    "analyze_critical_links": CREATE,
    "import_jiaf_inputs": MODIFY,
    "compute_jiaf_preliminary": MODIFY,
    "record_jiaf_decisions": MODIFY,
    "get_jiaf_decisions": READ,
    "finalize_jiaf_results": MODIFY,
    "compute_jiaf_patterns": MODIFY,
    "record_jiaf_setup": MODIFY,
    "get_jiaf_setup": READ,

    # -- styling_tools.py --
    "apply_categorized_style": MODIFY,
    "apply_land_cover_look": MODIFY,
    "apply_graduated_style": MODIFY,
    "apply_graduated_symbol_style": MODIFY,
    "apply_rule_based_style": MODIFY,
    "apply_heatmap_style": MODIFY,
    "apply_point_cluster_style": MODIFY,
    "hotspot_analysis": CREATE,
    "change_layer_color": MODIFY,
    "set_layer_transparency": MODIFY,
    "set_layer_symbol": MODIFY,         # M4: how an existing layer is drawn (display only)
    "set_label_style": MODIFY,
    "set_raster_style": MODIFY,
    "auto_arrange_layer_order": MODIFY,
    "set_layer_order": MODIFY,
    "save_layer_style": PUBLISH,
    "export_layer_sld": PUBLISH,
    "load_layer_style": MODIFY,

    # -- cartographic_advisory_tools.py --
    "recommend_visualization_method": READ,

    # -- system_tools.py --
    "search_web": READ,
    "gemini_grounded_search": READ,
    "openai_grounded_search": READ,
    "geocode_and_enrich": READ,
    "geocode_batch": READ,
    "execute_pyqgis_script": DELETE,

    # -- task_tools.py --
    "create_plan": CREATE,
    "set_task_preview": MODIFY,
    "update_task": MODIFY,
    "store_project_memory": CREATE,
    "store_global_memory": CREATE,

    # -- vector_tools.py --
    "get_layers": READ,
    "get_layer_extent": READ,
    "run_processing_batch": CREATE,     # R11-2: one approved algorithm over up to 20 layers into a new layer group; temporary results, your layers untouched
    "run_algorithm_in_place": MODIFY,   # R11-3: an approved in-place algorithm changes the user's own layer behind a preview, one undoable edit, left unsaved
    "load_stac_assets": CREATE,         # R3-2: windows of Sentinel-2 bands downloaded for the user's area into the project data folder, behind a size preview; nothing existing changes
    "run_processing_model": CREATE,     # R11-1: runs an approved-steps-only .model3 from the project folder; outputs are temporary new layers, nothing existing is changed
    "set_project_transform_context": MODIFY,   # R10-5: lists datum operations; setting one changes how every layer is reprojected, behind a preview
    "define_custom_crs": MODIFY,        # R10-5: validates a custom CRS, optionally makes it the project CRS (not added to the shared CRS database)
    "set_project_measurement": MODIFY,  # R10-5: project ellipsoid, distance and area units
    "set_canvas_decoration": MODIFY,    # R10-5: canvas decorations stored as project properties (hand-verified only)
    "get_raster_value": READ,           # R10-4: the value of a raster at a coordinate, nothing changed
    "raster_attribute_table": READ,     # R10-4: reads a raster's attribute table (at most 200 rows)
    "build_pyramids": CREATE,           # R10-4: writes a sidecar .ovr file next to the raster; replacing an existing one asks first, the raster itself is never rewritten
    "set_renderer": MODIFY,             # R10-3: changes how a layer is drawn (the previous style is saved in the layer style manager), data untouched
    "set_conditional_formatting": MODIFY,   # R10-2: attribute-table cell colours by expression, a project property, no data changes
    "set_map_tip": MODIFY,              # R10-2: the HTML hover bubble of a layer (expression fields only), a project property
    "add_feature_action": MODIFY,         # R10-2: only an open_url action; command, Python and program actions are refused by policy
    "add_virtual_field": MODIFY,        # R10-1: adds a computed field stored in the project, nothing written to the data
    "remove_virtual_field": MODIFY,     # R10-1: removes a virtual field only, a real column is refused
    "set_field_constraint": MODIFY,     # R10-1: sets or removes the rules QGIS enforces on a field (project property), existing features reported not changed
    "set_default_value": MODIFY,        # R10-1: sets or removes a field's default expression (project property), existing features untouched
    "identify_at_point": READ,          # R9-5: attributes and raster cell values at a coordinate, nothing changed
    "get_attributes": READ,
    # setSubsetString persists a query filter on the layer.
    "run_query": MODIFY,
    "buffer_analysis": CREATE,
    "highlight_features": READ,
    "remove_layer": DELETE,
    "rename_layer": MODIFY,
    "zoom_to_layer": READ,
    "toggle_visibility": MODIFY,
    # Hides duplicate copies, restyles population rasters and saves scratch layers; it never removes a layer.
    "tidy_project_layers": MODIFY,

    # -- engineering_tools.py -- pure calculations on supplied numbers; nothing in the project is read or changed.
    "parse_dms_location": READ,
    "assess_watershed_hydrology_request": READ,
    "calculate_rational_watershed_peak_flow": READ,
    "add_layer_from_path": CREATE,
    "add_overview_map": CREATE,
    "set_layout_guides_grid": MODIFY,
    "set_layout_atlas": MODIFY,
    "set_rule_based_labels": MODIFY,    # how labels are drawn; data untouched
    "set_label_callout": MODIFY,
    "set_point_marker": MODIFY,
    "set_layer_diagram": MODIFY,
    "set_raster_relief": MODIFY,
    "save_symbol_to_library": PUBLISH,  # writes the user's QGIS symbol database
    "list_saved_symbols": READ,
    "apply_saved_symbol": MODIFY,
    "rename_layer_group": MODIFY,
    "zoom_history": READ,               # moves the canvas only
    "get_layer_metadata": READ,
    "set_layer_metadata": MODIFY,
    "set_snapping_options": MODIFY,
    "create_relation": CREATE,
    "list_relations": READ,
    "set_layer_temporal": MODIFY,
    "set_project_time_range": MODIFY,
    "add_text_annotation": CREATE,
    "remove_annotations": DELETE,
    "add_postgis_layer": CREATE,
    "add_point_cloud_layer": CREATE,
    "set_layer_elevation": MODIFY,
    "set_project_terrain": MODIFY,
    "add_layout_chart": CREATE,
    "add_layout_elevation_profile": CREATE,
    "add_vector_tile_layer": CREATE,
    "add_3d_tiles_layer": CREATE,
    "create_virtual_layer": CREATE,
    "load_layer_definition": CREATE,
    "save_layer_definition": PUBLISH,
    "package_layers_offline": PUBLISH,
    "load_tabular_data_as_layer": CREATE,
    "apply_labels": MODIFY,
    "clip_layer": CREATE,
    "intersect_layers": CREATE,
    "union_layers": CREATE,
    "difference_layers": CREATE,
    "convex_hull": CREATE,
    "voronoi_polygons": CREATE,
    "delaunay_triangulation": CREATE,
    "find_nearest_features": CREATE,
    "convert_to_singlepart": CREATE,
    "simplify_geometry": CREATE,
    "field_statistics": READ,
    "select_by_location": READ,
    "invert_selection": READ,
    "dissolve_layer": CREATE,
    "merge_layers": CREATE,
    "spatial_join": CREATE,
    "join_by_attribute": CREATE,
    "calculate_area": MODIFY,
    "calculate_length": MODIFY,
    "estimate_road_speeds": MODIFY,
    "centroid": CREATE,
    "reproject_layer": CREATE,
    "fix_geometries": CREATE,
    "select_by_attribute": READ,
    "field_calculator": MODIFY,
    "get_feature_count": READ,
    "open_attribute_table": READ,
    "zoom_to_feature": READ,
    "get_crs": READ,
    "diagnose_topology": READ,
    "verify_crs_compatibility": READ,
    "obfuscate_sensitive_points": CREATE,

    # -- tool_operations_tools.py -- pure lookups over this same dict.
    "get_tool_operation_type": READ,
    "list_tools_by_operation_type": READ,

    # -- transaction_tools.py --
    "get_turn_transaction_log": READ,
    # Its only real effect is removing the layer(s) a past call added --
    # same category as remove_layer, and gated by the identical
    # confirmed=False -> PREVIEW_REQUIRED pattern.
    "undo_last_operation": DELETE,

    # -- representation_tools.py --
    "analyze_layer_for_visualization": READ,
    "recommend_map_representation": READ,
    "explain_current_representation": READ,
    "apply_recommended_representation": MODIFY,
}


def get_tool_operation_type(name):
    """Returns one of READ/CREATE/MODIFY/DELETE/PUBLISH for a registered
    tool name, or None if the name isn't in the taxonomy at all (unknown
    tool name -- not the same as an intentionally-unclassified one, since
    the completeness test guarantees there are no intentionally-unclassified
    entries for anything actually in TOOL_REGISTRY)."""
    return TOOL_OPERATION_TYPES.get(name)


def list_tools_by_operation_type(operation_type):
    """Returns the sorted list of tool names classified under one category.
    Raises ValueError on an unrecognized category rather than silently
    returning an empty list, which would look identical to "no tools in
    this real category"."""
    if operation_type not in VALID_OPERATION_TYPES:
        raise ValueError(
            f"Unknown operation type {operation_type!r}. Valid: {sorted(VALID_OPERATION_TYPES)}"
        )
    return sorted(name for name, op in TOOL_OPERATION_TYPES.items() if op == operation_type)

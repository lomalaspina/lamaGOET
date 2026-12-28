"""CIF-only replay in the viewer, without a companion model or restart."""
from pathlib import Path
import tempfile
import unittest
import numpy as np
from lamagoet_qt.adp_cloud import CloudModel, model_paths

CIF = """data_test
_cell_length_a 5
_cell_length_b 5
_cell_length_c 5
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
_space_group_name_H-M_alt 'P -1'
loop_
_symmetry_equiv_pos_as_xyz
'x,y,z'
'-x,-y,-z'
loop_
_atom_site_label
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
Cl1 .1 .2 .3
loop_
_atom_site_Cryst_label
_atom_site_Cryst_x
_atom_site_Cryst_y
_atom_site_Cryst_z
Cl1 .1 .2 .3
loop_
_atom_site_Cryst_ADP2_U_label
_atom_site_Cryst_ADP2_U_11
_atom_site_Cryst_ADP2_U_22
_atom_site_Cryst_ADP2_U_33
_atom_site_Cryst_ADP2_U_12
_atom_site_Cryst_ADP2_U_13
_atom_site_Cryst_ADP2_U_23
Cl1 .0275 .02 .02 0 0 0
_tonto_positive_covariance_role total_second_moment
_tonto_adp_schema_version 1
_tonto_adp_frame unique_fragment_cartesian
_tonto_adp_model mixture
_tonto_adp_fit_status converged
_tonto_adp_uncertainty joint_covariance
loop_
_tonto_adp_parameter_label
_tonto_adp_parameter_name
_tonto_adp_parameter_value
_tonto_adp_parameter_su
_tonto_adp_parameter_unit
_tonto_adp_parameter_role
Cl1 U_local_11 .02 .001 angstrom2 local
Cl1 U_local_22 .02 .001 angstrom2 local
Cl1 U_local_33 .02 .001 angstrom2 local
Cl1 U_local_12 0 .001 angstrom2 local
Cl1 U_local_13 0 .001 angstrom2 local
Cl1 U_local_23 0 .001 angstrom2 local
Cl1 separation_x .2 .003 angstrom shape
Cl1 separation_y 0 .003 angstrom shape
Cl1 separation_z 0 .003 angstrom shape
Cl1 logit -1.0986122886681098 .08 one shape
Cl1 population .25 .015 one derived
loop_
_tonto_umix_matrix_label
_tonto_umix_matrix_kind
_tonto_umix_matrix_id
""" + ''.join(f'_tonto_umix_matrix_{x}{y}\n' for x in 'xyz' for y in 'xyz') + """
. D 1 5 0 0 0 5 0 0 0 5
Cl1 S 1 -1 0 0 0 -1 0 0 0 -1
Cl1 R 1 1 0 0 0 1 0 0 0 1
"""


class MixtureCif(unittest.TestCase):
    def test_asu_instead_of_inverted_representative(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)/'report.cif'
            p.write_text(CIF)
            self.assertEqual(model_paths(p), [('Cl1',p.resolve())])
            m = CloudModel.read(p)
            np.testing.assert_allclose(m.nodes,[[-.15,0,0],[.05,0,0]],atol=1.e-14)
            np.testing.assert_allclose(m.weights,[.25,.75])
            np.testing.assert_allclose(m.mean,[.5,1,1.5])

    def test_no_inference_from_ellipsoid_or_corrupt_fields(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)/'report.cif'
            for old,new in [('mixture','other'),('Cl1 .0275','Cl1 .02'),
                            ('Cl1 R 1','Cl1 R 2'),('population .25','population .15'),
                            ('logit -1.0986122886681098 .08','logit -1.0986122886681098 0')]:
                with self.subTest(old=old):
                    p.write_text(CIF.replace(old,new))
                    with self.assertRaises(ValueError):
                        CloudModel.read(p)


if __name__ == '__main__':
    unittest.main()
